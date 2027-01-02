"""Start-up (0.8): bytecode reuse in every hook mode, a fast path when bytecode is not reused, lazy imports,
AIGATE_NO_BYTECODE, and the bench start-up budget.

Tests marked "guard" describe behaviour that already exists and must not be lost; the others fail until the feature is in."""
import os
import re
import shutil
import stat
import statistics
import subprocess
import sys
import time
from pathlib import Path

import pytest

from conftest import ROOT, SCRIPT, aigate
from test_bench_budget import bench, res, row
from test_bytecode_cache import (EVIL, LOADER, VERSION, VERSION_LINE, clean_version, copy_script, direct, env_for, forge,
                                 needs_sh, normal, pycs, posix_only, not_root, windows_only, via_loader)
from test_hooks import REAL, fake_bin, install_vendored, rerecord, run_hook
from test_installed_mode import in_venv, run_installed, venv  # (venv is a fixture)
from test_python_discovery import staged_clean

AGENT = {"CLAUDECODE": "1"}
# `ast` and `inspect` are not on this list: dataclasses imports inspect, which imports ast, and the rule table and the
# checker list are built from dataclass instances when the module is imported (see the CHANGELOG entry for start-up)
HEAVY_FOR_VERSION = ("ssl", "urllib", "tomllib", "subprocess", "concurrent", "hashlib", "json")


def run_py(args, env, cwd=None, stdin=None):
    return subprocess.run([sys.executable, *args], cwd=cwd, env=env, input=stdin, text=True, capture_output=True)


def imported_modules(args, env, cwd=None):
    """The modules a run imports, from `-X importtime` (stderr lines `import time: self | cumulative | name`)."""
    proc = run_py(["-X", "importtime", *args], env, cwd)
    names = set()
    for line in proc.stderr.splitlines():
        if line.startswith("import time:") and "|" in line:
            names.add(line.split("|")[-1].strip())
    assert names, proc.stderr[-500:]
    return proc, names


def heavy(names, forbidden):
    return sorted(n for n in names if n.split(".")[0] in forbidden)


def marked_copy(tmp_path, folder="marked"):
    """A copy of the gate that says, on stderr, whether it started as `__main__` (script mode) or as the loader's module."""
    dest = copy_script(tmp_path, folder)
    text = dest.read_text(encoding="utf-8")
    guard = 'if __name__ == "__main__":'
    assert guard in text
    dest.write_text(text.replace(guard, 'print("RUNAS " + __name__, file=sys.stderr)\n' + guard), encoding="utf-8",
                    newline="\n")
    return dest


def runas(proc):
    found = re.findall(r"^RUNAS (\S+)$", proc.stderr, re.M)
    assert len(found) == 1, proc.stderr
    return found[0]


STUB = '''import sys
def main():
    sys.stdout.write("argv=%r stdin=%r safe_path=%s path0=%r name=%s\\n" % (sys.argv[1:], sys.stdin.read(),
                     sys.flags.safe_path, sys.path[0] if sys.path else None, __name__))
    return 7
if __name__ == "__main__":
    sys.exit(main())
'''


def stub_script(tmp_path):
    dest = tmp_path / "stub dir" / "aigate_lite.py"
    dest.parent.mkdir(parents=True)
    dest.write_text(STUB, encoding="utf-8", newline="\n")
    return dest


def profile_env(repo, tmp_path, **extra):
    """The environment with the user's profile (USERPROFILE, HOME) set to tmp_path, so 'inside the profile' is under test control."""
    return {**repo.env, "USERPROFILE": str(tmp_path), "HOME": str(tmp_path), **extra}


# ------------------------------------------------------------------------------------------------ 1. reuse in every hook mode

@needs_sh
@pytest.mark.parametrize("mode", ["vendored", "path"])
def test_guard_the_vendored_and_path_hooks_reuse_bytecode_on_the_second_run(repo, tmp_path, mode):
    if mode == "vendored":
        install_vendored(repo)
    else:
        proc = repo.run("install")                                   # a loose script pins its own path: the "path" mode
        assert proc.returncode == 0 and "hook mode: path" in proc.stdout, proc.stdout + proc.stderr
        for kind in ("pre-commit", "pre-push"):                      # let PATH find python3, as install_vendored does
            hook = repo.path / ".git" / "hooks" / kind
            hook.write_text(re.sub(r"(?m)^PY='.*'$", "PY='/nonexistent/python'", hook.read_text(encoding="utf-8")),
                            encoding="utf-8", newline="\n")
        rerecord(repo)                                               # edited on purpose: record the hooks again
    repo.write("ok.py", "def add(a, b):\n    return a + b\n")
    repo.add()
    bin_dir = fake_bin(tmp_path, {"python3": REAL})
    cache = Path(repo.env["AIGATE_CACHE_DIR"])
    assert run_hook(repo, "pre-commit", bin_dir).returncode == 0
    [pyc] = pycs(cache)
    first = os.stat(pyc).st_mtime_ns
    time.sleep(0.05)
    second = run_hook(repo, "pre-commit", bin_dir)
    assert second.returncode == 0, second.stdout + second.stderr
    assert pycs(cache) == [pyc] and os.stat(pyc).st_mtime_ns == first          # read, not rewritten: a bytecode hit


@needs_sh
def test_guard_the_installed_hook_reuses_pythons_own_bytecode_on_the_second_run(venv, repo, tmp_path):
    assert in_venv(venv, repo, "setup").returncode == 0
    staged_clean(repo)
    purelib = subprocess.run([str(venv["py"]), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                             capture_output=True, text=True, check=True).stdout.strip()
    bin_dir = fake_bin(tmp_path, {})
    assert run_installed(repo, "pre-commit", bin_dir, extra_path=[venv["bin"]]).returncode == 0
    found = sorted(Path(purelib, "__pycache__").glob("aigate_lite.*.pyc"))
    assert len(found) == 1
    first = os.stat(found[0]).st_mtime_ns
    time.sleep(0.05)
    assert run_installed(repo, "pre-commit", bin_dir, extra_path=[venv["bin"]]).returncode == 0
    assert sorted(Path(purelib, "__pycache__").glob("aigate_lite.*.pyc")) == found
    assert os.stat(found[0]).st_mtime_ns == first


@needs_sh
def test_an_agents_hook_never_reads_or_writes_the_bytecode_directory(repo, tmp_path):
    install_vendored(repo, pinned=True)                               # an agent's commit uses the pinned interpreter only
    repo.commit("gate")                                                # an agent may not change .aigate/ itself
    repo.write("ok.py", "def add(a, b):\n    return a + b\n")
    repo.add()
    bin_dir = fake_bin(tmp_path, {})
    cache = Path(repo.env["AIGATE_CACHE_DIR"])
    assert run_hook(repo, "pre-commit", bin_dir).returncode == 0       # a person's run fills the cache
    [pyc] = pycs(cache)
    forge(repo.path / ".aigate" / "aigate_lite.py", pyc, EVIL)         # valid header for this source, hostile payload
    before = (pyc.read_bytes(), os.stat(pyc).st_mtime_ns)
    hook = repo.path / ".git" / "hooks" / "pre-commit"
    keep = [os.path.dirname(shutil.which("git")), os.path.dirname(shutil.which("sh"))]
    env = {**repo.env, **AGENT, "PATH": os.pathsep.join([str(bin_dir), *keep])}
    proc = subprocess.run([shutil.which("sh"), str(hook)], cwd=repo.path, env=env, text=True, capture_output=True)
    assert "PWNED" not in proc.stdout + proc.stderr and proc.returncode == 0, proc.stdout + proc.stderr
    assert (pyc.read_bytes(), os.stat(pyc).st_mtime_ns) == before and pycs(cache) == [pyc]


# ------------------------------------------------------------------------------------------------ 2. untrusted directories

@posix_only
@not_root
def test_a_group_or_world_writable_bytecode_dir_is_not_trusted(repo, tmp_path):
    script, cache = copy_script(tmp_path), tmp_path / "pyc-cache"
    env = env_for(repo, cache)
    via_loader(script, env, "--version")
    [pyc] = pycs(cache)
    forge(script, pyc, EVIL)
    os.chmod(cache / "pycache", 0o777)
    proc = via_loader(script, env, "--version")                        # still runs, and the forged payload is not
    assert clean_version(proc) and "PWNED" not in proc.stdout
    assert stat.S_IMODE(os.stat(cache / "pycache").st_mode) == 0o700           # the run tightened the directory


@windows_only
def test_windows_reuse_needs_a_directory_inside_the_users_profile(repo, tmp_path):
    script = copy_script(tmp_path)
    profile = tmp_path / "profile"
    inside, outside = profile / "cache", tmp_path / "elsewhere" / "cache"
    profile.mkdir()
    for cache, used in ((inside, True), (outside, False)):
        env = {**env_for(repo, cache), "USERPROFILE": str(profile)}
        for _ in range(2):
            assert clean_version(via_loader(script, env, "--version", cwd=repo.path))
        assert len(pycs(cache)) == (1 if used else 0), (cache, used)
        assert cache.exists() == used                                  # a refused directory is not even created


# ------------------------------------------------------------------------------------------------ 3. upgrades

def test_guard_replacing_the_vendored_source_invalidates_the_bytecode(repo, tmp_path):
    script, cache = copy_script(tmp_path), tmp_path / "pyc-cache"
    env = env_for(repo, cache)
    assert clean_version(via_loader(script, env, "--version"))
    [pyc] = pycs(cache)
    old_header = pyc.read_bytes()[:16]
    script.write_bytes(script.read_bytes().replace(f'__version__ = "{VERSION}"'.encode(), b'__version__ = "9.9.99"'))   # size changes
    upgraded = via_loader(script, env, "--version")
    assert upgraded.stdout.strip() == VERSION_LINE.replace(VERSION, "9.9.99", 1)
    new_header = pyc.read_bytes()[:16]
    assert new_header != old_header and pycs(cache) == [pyc]
    stamp = os.stat(pyc).st_mtime_ns
    assert via_loader(script, env, "--version").stdout == upgraded.stdout and os.stat(pyc).st_mtime_ns == stamp


# ------------------------------------------------------------------------------------------------ 4. lazy imports

def test_version_imports_none_of_the_heavy_modules(repo):
    env = {**repo.env}
    for args in ([str(SCRIPT), "--version"], ["-P", "-c", LOADER, str(SCRIPT), "--version"]):
        proc, names = imported_modules(args, env, cwd=repo.path)
        assert proc.returncode == 0
        assert heavy(names, HEAVY_FOR_VERSION) == [], args[:2]


def test_a_text_only_commit_without_a_config_needs_no_parser_network_or_toml(repo):
    repo.write("notes.txt", "hello\n")
    repo.add()
    proc, names = imported_modules([str(SCRIPT), "check", "--staged", "--offline", "--format", "json"], repo.env, repo.path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert heavy(names, ("ssl", "urllib", "tomllib", "concurrent")) == []


def test_a_config_file_is_what_brings_in_the_toml_parser(repo):
    repo.write(".aigate/lite.toml", "[gate]\ncache = false\n")
    repo.write("notes.txt", "hello\n")
    repo.add()
    proc, names = imported_modules([str(SCRIPT), "check", "--staged", "--offline", "--format", "json"], repo.env, repo.path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert heavy(names, ("tomllib",))


def test_every_lazily_loaded_module_imports_in_a_fresh_interpreter():
    code = ("import aigate_lite as a\n"
            "assert a.LAZY_MODULES, 'no lazy modules named'\n"
            "for name in a.LAZY_MODULES:\n"
            "    assert getattr(getattr(a, name), '__name__') == name, name\n"
            "print('ok', *a.LAZY_MODULES)\n")
    proc = run_py(["-c", code], {**os.environ, "PYTHONPATH": str(ROOT)}, cwd=ROOT)
    assert proc.returncode == 0 and proc.stdout.startswith("ok"), proc.stderr


# ------------------------------------------------------------------------------------------------ 5. every command still works

def test_every_command_runs_with_lazy_imports(repo):
    repo.write("ok.py", "import os\n\n\ndef add(a, b):\n    return a + b\n")
    repo.write("web/app.js", "export const x = 1;\n")
    repo.add()
    plan = [("check", ["check", "--offline", "--no-commands"], (0, 1)), ("audit", ["audit", "--offline", "--no-commands"], (0, 1)),
            ("review", ["review", "--staged", "--offline"], (0, 1)), ("setup", ["setup", "--yes", "--force"], (0,)),
            ("install", ["install", "--force", "--yes"], (0,)), ("scope", ["scope", "show"], (0,)),
            ("explain", ["explain"], (0,)), ("trust", ["trust"], (0, 1)), ("doctor", ["doctor", "--offline"], (0, 1)),
            ("baseline", ["baseline"], (0, 1)), ("fix", ["fix"], (0, 1)), ("unvendor", ["unvendor", "--force"], (0, 1)),
            ("uninstall", ["uninstall"], (0,)), ("init", ["init"], (0, 1)),
            ("ci", ["ci", "--range", "HEAD..HEAD", "--offline"], (0,)), ("agent-setup", ["agent-setup", "--list"], (0,)),
            ("agents-md", ["agents-md"], (0,)), ("replay", ["replay", "--last", "2"], (0,))]
    commands = set(aigate.build_parser()._subparsers._group_actions[0].choices)
    assert len(commands) == 18 and {p[0] for p in plan} == commands, "a command is missing from this smoke run"
    for name, args, ok in plan:
        proc = repo.run(*args, env={"AIGATE_DEBUG": "1"})
        assert proc.returncode in ok and "Traceback" not in proc.stderr, (name, proc.returncode, proc.stderr[-400:])
        assert name != "ci" or "the range is empty" in proc.stderr          # an explicit empty range passes, with a note
        assert proc.stdout.strip() or proc.stderr.strip() or name in ("uninstall",), name


# ------------------------------------------------------------------------------------------------ 6. the no-reuse path

NO_REUSE_CASES = {
    "an AI agent": lambda repo, tmp: ({**AGENT}, tmp / "pyc-cache"),
    "AIGATE_NO_BYTECODE": lambda repo, tmp: ({"AIGATE_NO_BYTECODE": "1"}, tmp / "pyc-cache"),
    "an unusable directory": lambda repo, tmp: ({}, tmp / "not-a-dir"),
    "a directory inside the repository": lambda repo, tmp: ({}, repo.path / ".cache"),
}


@pytest.mark.parametrize("case", sorted(NO_REUSE_CASES))
def test_no_reuse_runs_the_script_itself_not_an_in_process_compile(repo, tmp_path, case):
    extra, cache = NO_REUSE_CASES[case](repo, tmp_path)
    if cache.name == "not-a-dir":
        cache.write_text("x", encoding="utf-8", newline="\n")
    script = marked_copy(tmp_path)
    env = {k: v for k, v in env_for(repo, cache).items() if k not in aigate.BUILTIN_AGENT_ENV}
    proc = via_loader(script, {**env, **extra}, "--version", cwd=repo.path)
    assert proc.stdout.strip() == VERSION_LINE and proc.returncode == 0
    assert runas(proc) == "__main__"                                 # python's own file parser, at script-mode speed
    if "AIGATE_NO_BYTECODE" in extra:
        assert not cache.exists()                                    # nothing read, nothing written


def test_a_trusted_directory_still_reuses_bytecode_in_process(repo, tmp_path):
    script, cache = marked_copy(tmp_path), tmp_path / "pyc-cache"
    env = profile_env(repo, tmp_path, AIGATE_CACHE_DIR=str(cache))
    for _ in range(2):
        proc = via_loader(script, env, "--version", cwd=repo.path)
        assert proc.stdout.strip() == VERSION_LINE and runas(proc) == "aigate_lite"
    assert len(pycs(cache)) == 1


def test_no_bytecode_variable_neither_reads_nor_writes(repo, tmp_path):
    script, cache = copy_script(tmp_path), tmp_path / "pyc-cache"
    env = profile_env(repo, tmp_path, AIGATE_CACHE_DIR=str(cache))
    via_loader(script, env, "--version")
    [pyc] = pycs(cache)
    forge(script, pyc, EVIL)
    before = (pyc.read_bytes(), os.stat(pyc).st_mtime_ns)
    off = via_loader(script, {**env, "AIGATE_NO_BYTECODE": "1"}, "--version")
    assert off.stdout.strip() == VERSION_LINE and "PWNED" not in off.stdout
    assert (pyc.read_bytes(), os.stat(pyc).st_mtime_ns) == before and pycs(cache) == [pyc]


@pytest.mark.parametrize("extra", [AGENT, {"AIGATE_NO_BYTECODE": "1"}])
def test_the_fast_path_keeps_the_exit_code_stdin_arguments_and_isolation(repo, tmp_path, extra):
    stub = stub_script(tmp_path)
    env = {k: v for k, v in env_for(repo, tmp_path / "pyc-cache").items() if k not in aigate.BUILTIN_AGENT_ENV}
    proc = subprocess.run([sys.executable, "-P", "-c", LOADER, str(stub), "a b", "--x=1"], cwd=repo.path,
                          env={**env, **extra}, input="refs from git\n", text=True, capture_output=True)
    assert proc.returncode == 7, proc.stderr                                  # the exit code comes through
    out = proc.stdout
    assert "argv=['a b', '--x=1']" in out and "stdin='refs from git" in out
    assert "safe_path=True" in out                                             # -P semantics survive the second process
    assert str(stub.parent) not in out.split("path0=")[1].split(" name=")[0]   # the script's folder is not on sys.path
    assert "name=__main__" in out and not (tmp_path / "pyc-cache").exists()


@pytest.mark.parametrize("args", [["--version"], ["check", "--format", "json"], ["check", "--color", "never"], ["explain"]])
@pytest.mark.parametrize("extra", [{}, AGENT])
def test_every_route_prints_the_same_bytes(repo, tmp_path, args, extra):
    repo.write("a.py", "eval(x)\n")
    repo.add()
    script, cache = copy_script(tmp_path), tmp_path / "pyc-cache"
    env = {k: v for k, v in profile_env(repo, tmp_path, AIGATE_CACHE_DIR=str(cache)).items()
           if k not in aigate.BUILTIN_AGENT_ENV}
    env.update(extra)
    want = normal(direct(script, env, *args, cwd=repo.path))
    routes = [via_loader(script, env, *args, cwd=repo.path), via_loader(script, env, *args, cwd=repo.path),
              via_loader(script, {**env, "AIGATE_NO_BYTECODE": "1"}, *args, cwd=repo.path)]
    for proc in routes:
        assert normal(proc) == want


@pytest.mark.serial        # compares wall-clock medians of two start-up routes, so nothing else may compete for the CPU
def test_the_no_reuse_fallback_is_not_slower_than_script_mode(repo, tmp_path):
    script, cache = copy_script(tmp_path), tmp_path / "pyc-cache"
    env = {k: v for k, v in env_for(repo, cache).items() if k not in aigate.BUILTIN_AGENT_ENV}
    env.update(AGENT)                                                         # an agent never reuses bytecode
    commands = {"script": [sys.executable, str(script), "--version"],
                "fallback": [sys.executable, "-P", "-c", LOADER, str(script), "--version"]}
    for cmd in commands.values():
        subprocess.run(cmd, cwd=repo.path, env=env, capture_output=True)       # warm the OS file cache
    times = {k: [] for k in commands}
    for i in range(9):
        for k in (commands if i % 2 == 0 else reversed(list(commands))):
            t = time.perf_counter()
            subprocess.run(commands[k], cwd=repo.path, env=env, capture_output=True, check=True)
            times[k].append(time.perf_counter() - t)
    script_s, fallback_s = (statistics.median(times[k]) for k in ("script", "fallback"))
    assert fallback_s <= script_s * 1.3 + 0.06, f"script mode {script_s * 1000:.0f} ms, loader fallback {fallback_s * 1000:.0f} ms"


# ------------------------------------------------------------------------------------------------ 8. the bench budget

def test_the_startup_row_fails_at_thirty_percent_against_the_same_runs_base():
    assert bench.against_gates(res(row(100, 120), row(131, 124), "startup"), budget=20)       # median +31%, p95 only +3%
    fails = bench.against_gates(res(row(100, 120), row(131, 124), "startup"), budget=20)
    assert "startup" in fails[0] and "30" in fails[0]
    assert bench.against_gates(res(row(100, 120), row(129, 124), "startup"), budget=20) == []
    assert bench.against_gates(res(row(100, 120), row(131, 124), "A"), budget=20) == []        # only the start-up row


def test_the_startup_ratio_is_measured_against_python_in_the_same_run():
    run = {"python_noop": {"median_ms": 40.0}, "startup-hook": {"median_ms": 140.0}}
    assert bench.startup_ratio(run) == 3.5
    assert bench.ratio_failures(run, 3.5) == [] and bench.ratio_failures(run, 3.4)
    assert bench.ratio_failures({"python_noop": {"median_ms": 40.0}}, 3.5) == []               # no hook row: nothing to judge


def test_the_hook_start_up_row_is_measured_on_every_os():
    cmd = bench.startup_hook_command(sys.executable, str(SCRIPT))
    assert cmd and cmd[:3] == [sys.executable, "-P", "-c"] and cmd[-1] == "--version"


def test_without_a_second_interpreter_the_script_is_compiled_in_process_and_still_runs(repo, tmp_path):
    script, cache = marked_copy(tmp_path), tmp_path / "pyc-cache"
    driver = "import sys; sys.executable = " + repr(str(tmp_path / "no-such-python")) + "; exec(" + repr(LOADER) + ")"
    env = {k: v for k, v in env_for(repo, cache).items() if k not in aigate.BUILTIN_AGENT_ENV}
    proc = subprocess.run([sys.executable, "-P", "-c", driver, str(script), "--version"], cwd=repo.path,
                          env={**env, **AGENT}, text=True, capture_output=True)
    assert proc.returncode == 0 and proc.stdout.strip() == VERSION_LINE, proc.stderr
    assert runas(proc) == "aigate_lite" and not cache.exists()                # compiled here, nothing cached for an agent


# ------------------------------------------------------------------------------------------------ which agents the hook can see

CONFIG_AGENT = '[provenance]\nagent_env = ["MYAGENT"]\n'
HOOK_SIGNALS = ("CLAUDECODE", "AI_AGENT", "GEMINI_CLI", "AIGATE_AGENT", "CODEX_THREAD_ID", "CURSOR_AGENT", "OPENCODE", "CLINE_ACTIVE",
                "AIGATE_PROVENANCE")


def test_guard_the_hook_loader_only_sees_the_builtin_agent_signals(repo, tmp_path):
    # an agent declared in [provenance] agent_env counts as an agent for the gate, but the loader (it runs before any
    # config is read) cannot know the variable: it reuses and writes bytecode as for a person
    script, cache = copy_script(tmp_path), tmp_path / "pyc-cache"
    env = {k: v for k, v in profile_env(repo, tmp_path, AIGATE_CACHE_DIR=str(cache)).items() if k not in aigate.BUILTIN_AGENT_ENV}
    assert clean_version(via_loader(script, {**env, "MYAGENT": "1"}, "--version", cwd=repo.path))
    assert len(pycs(cache)) == 1


def _hook_wrote_bytecode(repo, tmp_path, env):
    script = copy_script(tmp_path)
    assert clean_version(via_loader(script, env, "--version", cwd=repo.path))
    found = [p for top in (tmp_path, repo.path) for p in top.rglob("aigate_lite.*.opt*.pyc")]
    return bool(found)


def _profile_outside(repo, tmp_path):
    inner = tmp_path / "profile"
    inner.mkdir()
    return {"USERPROFILE": str(inner), "HOME": str(inner)}


CONDITIONS = {
    "default": lambda repo, tmp_path: {},
    "no-bytecode": lambda repo, tmp_path: {"AIGATE_NO_BYTECODE": "1"},
    "directory-in-repo": lambda repo, tmp_path: {"AIGATE_CACHE_DIR": str(repo.path / ".cache")},
    "relative-directory": lambda repo, tmp_path: {"AIGATE_CACHE_DIR": "relcache"},
}
if os.name == "nt":                                   # only Windows requires the directory to lie inside the profile
    CONDITIONS["outside-profile"] = _profile_outside
WHO = {"person": {}, "builtin-agent": {"CLAUDECODE": "1"}, "config-agent": {"MYAGENT": "1"},
       "provenance-agent": {"AIGATE_PROVENANCE": "agent"}}


@pytest.mark.parametrize("who", sorted(WHO))
@pytest.mark.parametrize("condition", sorted(CONDITIONS))
def test_the_loader_writes_bytecode_only_for_a_person_or_a_config_declared_agent_in_a_usable_directory(repo, tmp_path, condition, who):
    repo.write(".aigate/lite.toml", CONFIG_AGENT)
    env = {k: v for k, v in profile_env(repo, tmp_path, AIGATE_CACHE_DIR=str(tmp_path / "pyc-cache")).items()
           if k not in aigate.BUILTIN_AGENT_ENV}
    env = {**env, **CONDITIONS[condition](repo, tmp_path), **WHO[who]}
    wrote = _hook_wrote_bytecode(repo, tmp_path, env)
    assert wrote == (condition == "default" and who in ("person", "config-agent")), (condition, who, wrote)


def test_the_docs_name_exactly_the_signals_the_hook_sees():
    docs = (ROOT / "docs" / "CONFIGURATION.md").read_text(encoding="utf-8")
    paragraph = docs[docs.index("Start-up (hooks)"):].split("\n\n")[0]
    for signal in HOOK_SIGNALS:
        assert signal in paragraph, signal
    assert "agent_env" in paragraph                                       # and says what is not seen
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = log[:log.index("\n## 0.7.0")]
    assert "every commit made by an AI agent" not in unreleased and "agents never read or write" not in unreleased


@windows_only
@pytest.mark.parametrize("status", [0xC0000409, 0xC000013A])
def test_a_windows_crash_status_comes_through_the_fast_path_unchanged(repo, tmp_path, status):
    stub = tmp_path / "crash dir" / "aigate_lite.py"
    stub.parent.mkdir()
    stub.write_text(f"import os\ndef main():\n    os._exit({status - 2**32})\nif __name__ == '__main__':\n    main()\n", encoding="utf-8", newline="\n")
    env = {k: v for k, v in env_for(repo, tmp_path / "pyc-cache").items() if k not in aigate.BUILTIN_AGENT_ENV}
    want = subprocess.run([sys.executable, "-P", str(stub)], cwd=repo.path, env=env).returncode
    got = subprocess.run([sys.executable, "-P", "-c", LOADER, str(stub)], cwd=repo.path, env={**env, **AGENT}).returncode
    assert want == status and got == status


@posix_only
def test_a_signal_death_of_the_script_becomes_128_plus_the_signal(repo, tmp_path):
    stub = tmp_path / "kill dir" / "aigate_lite.py"
    stub.parent.mkdir()
    stub.write_text("import os, signal\ndef main():\n    os.kill(os.getpid(), signal.SIGTERM)\nif __name__ == '__main__':\n    main()\n", encoding="utf-8", newline="\n")
    env = {k: v for k, v in env_for(repo, tmp_path / "pyc-cache").items() if k not in aigate.BUILTIN_AGENT_ENV}
    got = subprocess.run([sys.executable, "-P", "-c", LOADER, str(stub)], cwd=repo.path, env={**env, **AGENT}).returncode
    assert got == 128 + 15
