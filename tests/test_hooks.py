import json
import os
import shutil
import subprocess
import sys

import pytest

from conftest import SCRIPT, aigate, find

AWS = "AKIA" + "qwertyuiopasdfgh".upper()                 # split so this file is not itself a finding
SH = shutil.which("sh")
needs_sh = pytest.mark.skipif(SH is None, reason="no POSIX sh on this machine")


# ---------------------------------------------------------------- rendering

def test_vendored_hook_tries_python3_python_then_py_launcher():
    text = aigate.hook_script("pre-commit", True, sys.executable, str(SCRIPT))
    # F2: was "for c in python3 python 'py -3'; do". The old three stay first and in this order; versioned
    # names (newest first) and the py launcher's versions were added between them and the plain `py -3`.
    assert ("for c in python3 python python3.14 python3.13 python3.12 python3.11 "
            "'py -3.14' 'py -3.13' 'py -3.12' 'py -3.11' 'py -3'; do") in text   # first working one wins
    assert "sys.version_info >= (3, 11)" in text and "</dev/null" in text
    assert ".aigate/aigate_lite.py" in text and "\r" not in text


def test_absolute_paths_with_spaces_and_quotes_are_single_quoted():
    py, script = "C:\\Program Files\\Py 3\\python.exe", "/home/o'neil/my tools/aigate_lite.py"
    text = aigate.hook_script("pre-push", False, py, script)
    assert "PY='C:/Program Files/Py 3/python.exe'" in text
    assert "SCRIPT='/home/o'\\''neil/my tools/aigate_lite.py'" in text


# ---------------------------------------------------------------- running under sh

def fake_bin(tmp_path, stubs):
    d = tmp_path / "bin"
    d.mkdir()
    missing = 'echo "not installed" >&2; exit 127'
    versioned = {f"python{v}": missing for v in aigate.PY_VERSIONS}
    stubs = {"python3": missing, "python": missing, **versioned, "py": missing, **stubs}   # never fall through to a real one
    for name, body in stubs.items():
        p = d / name
        p.write_bytes(("#!/bin/sh\n" + body + "\n").encode())
        p.chmod(0o755)
    return d


def run_hook(repo, kind, bin_dir, stdin=""):
    hook = repo.path / ".git" / "hooks" / kind
    keep = [os.path.dirname(shutil.which("git")), os.path.dirname(SH)]
    env = {**repo.env, "PATH": os.pathsep.join([str(bin_dir), *keep])}
    return subprocess.run([SH, str(hook)], cwd=repo.path, env=env, input=stdin, text=True, capture_output=True)


REAL = "exec '" + sys.executable.replace("\\", "/").replace("'", "'\\''") + "' \"$@\""
BROKEN = 'echo "Python was not found; run without arguments to install from the Microsoft Store" >&2; exit 9009'


def unpin(repo):
    """Point every installed hook's pin at a path that does not exist, so the PATH search is what the test exercises."""
    for kind in ("pre-commit", "pre-push"):
        hook = repo.path / ".git" / "hooks" / kind
        lines = hook.read_text(encoding="utf-8").split(chr(10))
        i = next(n for n, line in enumerate(lines) if line.startswith("PY='"))
        lines[i] = "PY='/nonexistent/pinned/python'"
        hook.write_bytes(chr(10).join(lines).encode())


def rerecord(repo):
    """The test edited the installed hooks on purpose; sign the integrity record again, as a person's `setup` would, so that the
    hooks are not reported as changed (the test is about which Python the hook finds, not about integrity)."""
    code = f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r}); import aigate_lite as a; a.save_record(a.Repo.discover())"
    subprocess.run([sys.executable, "-c", code], cwd=repo.path, env=repo.env, check=True)


def install_vendored(repo, pinned=False):
    """Install the vendored hooks. Installs now pin the interpreter (F2); by default the pin is removed again so
    that the scenarios below keep exercising discovery over PATH. `pinned=True` keeps it."""
    assert repo.run("install", "--vendor").returncode == 0
    if not pinned:
        unpin(repo)
        rerecord(repo)


@needs_sh
def test_hook_skips_a_broken_python3_stub(repo, tmp_path):
    install_vendored(repo)
    repo.write("bad.py", f'K = "{AWS}"\n')
    repo.add()
    proc = run_hook(repo, "pre-commit", fake_bin(tmp_path, {"python3": BROKEN, "python": REAL}))
    assert proc.returncode == 1 and "secrets.hardcoded" in proc.stdout, proc.stderr


@needs_sh
def test_hook_falls_back_to_py_launcher_and_passes_clean_code(repo, tmp_path):
    install_vendored(repo)
    repo.write("ok.py", "def add(a, b):\n    return a + b\n")
    repo.add()
    launcher = 'if [ "$1" = "-3" ]; then shift; fi\n' + REAL
    proc = run_hook(repo, "pre-commit", fake_bin(tmp_path, {"python3": BROKEN, "python": BROKEN, "py": launcher}))
    assert proc.returncode == 0, proc.stdout + proc.stderr


@needs_sh
def test_hook_without_any_python_stops_with_a_message(repo, tmp_path):
    install_vendored(repo)
    repo.write("ok.py", "x = 1\n")
    repo.add()
    proc = run_hook(repo, "pre-commit", fake_bin(tmp_path, {"python3": BROKEN}))
    assert proc.returncode == 1 and "no Python 3.11+ found" in proc.stderr


@needs_sh
def test_pre_push_hook_with_crlf_refs_and_space_in_repo_path(tmp_path):
    from conftest import GitRepo
    (tmp_path / "my repo").mkdir()
    repo = GitRepo(tmp_path / "my repo", tmp_path / "cache")
    repo.write("leak.py", f'K = "{AWS}"\n')
    repo.commit("leak")
    install_vendored(repo)
    head = repo.git("rev-parse", "HEAD").stdout.strip()
    refs = f"refs/heads/main {head} refs/heads/main {'0' * 40}\r\n"
    proc = run_hook(repo, "pre-push", fake_bin(tmp_path, {"python": REAL}), stdin=refs)
    assert proc.returncode == 1 and "secrets.hardcoded" in proc.stdout, proc.stderr


# ---------------------------------------------------------------- Windows fixes

def test_install_force_keeps_the_old_hook(repo):
    # Guards the Windows bug (renaming the hook while it was still open); POSIX allows that rename anyway.
    hooks = repo.path / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "pre-commit").write_text("#!/bin/sh\necho old\n", encoding="utf-8", newline="\n")
    assert repo.run("install", "--force").returncode == 0
    assert (hooks / "pre-commit.local").read_text() == "#!/bin/sh\necho old\n"


def test_text_output_survives_a_non_utf8_pipe(repo):
    repo.write("a.py", "eval(x)\n")
    repo.add()
    proc = repo.run("check", "--color", "never", env={"PYTHONIOENCODING": "cp1252"})
    assert proc.returncode == 1 and "commit stopped" in proc.stdout and "Traceback" not in proc.stderr


def test_json_output_is_unchanged_on_a_non_utf8_pipe(repo):
    repo.write("a.py", "eval(x)\n")
    repo.add()
    proc = repo.run("check", "--format", "json", env={"PYTHONIOENCODING": "cp1252"})
    assert find(json.loads(proc.stdout), "security.eval")


# ---------------------------------------------------------------- the commit-msg hook (third hook kind)

def hook_kinds(repo):
    return sorted(p.name for p in (repo.path / ".git" / "hooks").iterdir() if not p.name.endswith(".sample"))


def clean_env(repo, **extra):
    from cache_helpers import clean_env as base
    return base(repo, **extra)


def test_install_writes_all_three_hooks_and_uninstall_removes_them(repo):
    proc = repo.run("install", env=clean_env(repo))
    assert proc.returncode == 0 and "installed commit-msg hook" in proc.stdout, proc.stdout + proc.stderr
    assert hook_kinds(repo) == ["commit-msg", "pre-commit", "pre-push"]
    assert all(aigate.HOOK_MARK in (repo.path / ".git" / "hooks" / k).read_text(encoding="utf-8") for k in hook_kinds(repo))
    gone = repo.run("uninstall", env=clean_env(repo))
    assert gone.returncode == 0 and "removed commit-msg hook" in gone.stdout and hook_kinds(repo) == []


def test_install_without_pre_push_still_writes_commit_msg(repo):
    assert repo.run("install", "--no-pre-push", env=clean_env(repo)).returncode == 0
    assert hook_kinds(repo) == ["commit-msg", "pre-commit"]


def test_setup_writes_the_commit_msg_hook_too(repo):
    assert repo.run("setup", env=clean_env(repo)).returncode == 0
    assert "commit-msg" in hook_kinds(repo)


def test_a_foreign_commit_msg_hook_makes_install_stop_before_anything_is_written(repo):
    hooks = repo.path / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "commit-msg").write_text("#!/bin/sh\nnpx --no -- commitlint --edit \"$1\"\n", encoding="utf-8", newline="\n")
    proc = repo.run("install", env=clean_env(repo))
    assert proc.returncode == 1 and "looks like: commitlint" in proc.stdout and "commit-msg.local" in proc.stdout
    assert hook_kinds(repo) == ["commit-msg"]
    assert repo.run("install", "--force", env=clean_env(repo)).returncode == 0
    assert "commitlint" in (hooks / "commit-msg.local").read_text(encoding="utf-8")
    assert repo.run("uninstall", env=clean_env(repo)).returncode == 0
    assert "commitlint" in (hooks / "commit-msg").read_text(encoding="utf-8") and not (hooks / "commit-msg.local").exists()


def test_trailer_false_skips_the_commit_msg_hook_and_removes_ours(repo):
    assert repo.run("install", env=clean_env(repo)).returncode == 0 and "commit-msg" in hook_kinds(repo)
    repo.write(".aigate/lite.toml", "version = 1\n\n[gate]\ntrailer = false\n")
    proc = repo.run("install", env=clean_env(repo))
    assert proc.returncode == 0 and "commit-msg hook not installed ([gate] trailer = false)" in proc.stdout
    assert hook_kinds(repo) == ["pre-commit", "pre-push"]


def test_trailer_false_restores_a_chained_commit_msg_hook(repo):
    hooks = repo.path / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    (hooks / "commit-msg").write_text("#!/bin/sh\necho mine\n", encoding="utf-8", newline="\n")
    assert repo.run("install", "--force", env=clean_env(repo)).returncode == 0
    repo.write(".aigate/lite.toml", "version = 1\n\n[gate]\ntrailer = false\n")
    assert repo.run("install", env=clean_env(repo)).returncode == 0
    assert (hooks / "commit-msg").read_text(encoding="utf-8") == "#!/bin/sh\necho mine\n" and not (hooks / "commit-msg.local").exists()


def test_the_framework_snippets_have_a_commit_msg_stage():
    for snippet in (aigate.PRE_COMMIT_SNIPPET, aigate.PRE_COMMIT_INSTALLED_SNIPPET):
        assert "id: aigate-lite-msg" in snippet and "stages: [commit-msg]" in snippet and "check --commit-msg" in snippet
        assert "pass_filenames: true" in snippet.split("aigate-lite-msg", 1)[1]


def test_the_pre_commit_framework_text_names_the_commit_msg_install_flag(repo):
    repo.write(".pre-commit-config.yaml", "repos: []\n")
    proc = repo.run("install", "--mode", "installed", env=clean_env(repo))
    assert proc.returncode == 1 and "-t commit-msg" in proc.stdout and "aigate-lite-msg" in proc.stdout


def test_a_core_hookspath_refusal_names_the_commit_msg_line_and_the_order_with_lint_staged(repo):
    repo.git("config", "core.hooksPath", ".husky")
    proc = repo.run("install", "--mode", "installed", env=clean_env(repo))
    assert proc.returncode == 1 and '.husky/commit-msg' in proc.stdout and 'check --commit-msg "$1"' in proc.stdout
    assert "after" in proc.stdout and "lint-staged" in proc.stdout
    vendored = repo.run("install", "--vendor", env=clean_env(repo))
    assert 'python3 .aigate/aigate_lite.py check --commit-msg "$1"' in vendored.stdout


# ---------------------------------------------------------------- hook integrity: what the generated hooks say

INTEGRITY_MARK = "# aigate-lite integrity: recorded"


def test_every_hook_kind_and_mode_carries_the_integrity_marker_and_only_vendored_hooks_carry_an_approval_line():
    approved = ["a" * 64 + ":0.9.0", "b" * 64 + ":0.8.0"]
    for kind in ("pre-commit", "pre-push", "commit-msg"):
        vendored = aigate.hook_script(kind, True, sys.executable, str(SCRIPT), approved=approved)
        path = aigate.hook_script(kind, False, sys.executable, str(SCRIPT))
        installed = aigate.hook_script(kind, False, sys.executable, str(SCRIPT), mode="installed")
        for text in (vendored, path, installed):
            assert INTEGRITY_MARK in text.splitlines()[:4] and "\r" not in text
        assert f"GATE_OK='{approved[0]} {approved[1]}'" in vendored.splitlines()
        assert ' "$SCRIPT" --aigate-pin "$GATE_OK" --aigate-record "$HOOK_DIR/../aigate/installed" check ' in vendored
        for text in (path, installed):
            assert "GATE_OK=" not in text and '"$GATE_OK"' not in text and ' "$SCRIPT" --aigate-pin' not in text
        assert aigate.hook_mode(vendored) == "vendored" and aigate.hook_mode(path) == "path"


def test_vendored_and_path_hooks_use_p_for_a_person_and_i_for_an_agent_and_no_tr_for_a_person():
    for vendored in (True, False):
        text = aigate.hook_script("pre-commit", vendored, sys.executable, str(SCRIPT), approved=[] if vendored else ())
        assert "PYOPT=-P; [ -n \"$AGENT\" ] && PYOPT=-I" in text and '"$PY" $PYFLAG $PYOPT -c "$LOADER"' in text
        assert text.count("| tr ") <= 2 and "[ -n \"$AIGATE_PROVENANCE\" ] &&" in text          # tr only when it is set
        assert aigate.HOOK_AGENT_TEST in text
