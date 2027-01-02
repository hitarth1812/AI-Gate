"""The parallel audit: `audit` and `check --all` run the per-file rules of a big audit in worker processes and print exactly
what one process prints. The law (tests 1, 4, 7 and 9): the JSON, SARIF, GitHub and agent output of any number of jobs is the
same bytes as one job (only stats.seconds, and the text header's elapsed time and "(N jobs)", may differ), as a person and as an
AI agent, with the result cache off, cold and warm. The rest pins what makes that true: a failing worker never loses a finding,
the pool never starts for a hook run, one start method serves every launch mode, and a worker writes nothing."""
import ast
import dataclasses
import datetime as dt
import json
import os
import pickle
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from cache_helpers import OPT_IN, class_a_fixture, clean_env, run_tool, shard_files
from conftest import ROOT, SCRIPT, GitRepo, aigate
from test_audit_equivalence import GENERATED, NOTES, build
import test_installed_mode

installed_venv = test_installed_mode.venv      # a module-scoped fixture: a wheel installed into a virtual environment

POOL_LINE = re.compile(r"parallel audit: (\d+) workers?(?: \(pids ([\d, ]+)\))?")


# ------------------------------------------------------------------------------------------------ fixtures and helpers

def secret(i):
    """A provider key that differs per file (built at run time: this file is scanned by the repository's own gate)."""
    return "AKIA" + f"{i:04d}QWERTYUIOPA"[:16].upper()


def small_file(i):
    kind = i % 8
    if kind == 0:
        return f"mod/clean{i:03d}.py", f"import json\n\n\ndef dump_{i}(x):\n    return json.dumps([x, {i}])\n"
    if kind == 1:
        return f"mod/risky{i:03d}.py", (f"def run_{i}(cmd, f):\n    eval(cmd)\n    try:\n        f()\n    except Exception:\n"
                                        f"        pass\n    return {i}\n")
    if kind == 2:
        return f"mod/key{i:03d}.py", f'API_KEY = "{secret(i)}"\n\n\ndef get_{i}():\n    return API_KEY\n'
    if kind == 3:
        return f"web/ui{i:03d}.js", f"export function f{i}(a) {{\n  console.log(a);\n  debugger;\n  return a; // @ts-ignore\n}}\n"
    if kind == 4:
        return f"svc/run{i:03d}.go", (f"package svc\n\nimport \"os/exec\"\n\nfunc Run{i}(cmd string) {{\n"
                                      f"\texec.Command(\"sh\", \"-c\", cmd)\n}}\n")
    if kind == 5:
        return f"mod/todo{i:03d}.py", f"x = {i}  # noqa\n# TODO later\n\n\ndef f_{i}():\n    pass\n"
    if kind == 6:
        return f"web/clean{i:03d}.js", f"export function total{i}(items) {{\n  return items.length + {i};\n}}\n"
    body = "".join(f"    x = x + {n}\n" for n in range(70))
    return f"mod/long{i:03d}.py", f"def long_{i}(x):\n{body}    return x\n"


def many_files(n=300):
    """About `n` files: the fixture of every per-file rule once at the root, four more copies of its rule files, the lexer-note
    files, a generated file and small files of every kind (clean, risky, a key, JavaScript, Go, suppressions, a long function)."""
    files = {**class_a_fixture(), **NOTES, **GENERATED}
    for c in range(4):
        for rel, text in class_a_fixture().items():
            if rel not in ("pyproject.toml", "svc/go.mod"):
                files[f"copy{c}/{rel}"] = text
    i = 0
    while len(files) < n:
        rel, text = small_file(i)
        files[rel] = text
        i += 1
    return files


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    """One repository of 300 files shared by the tests that only read it (each run gets its own cache folder)."""
    base = tmp_path_factory.mktemp("pool")
    (base / "repo").mkdir()
    r = GitRepo(base / "repo", base / "cache")
    r.write("README.md", "# demo\n")
    for rel, text in many_files().items():
        r.write(rel, text)
    r.commit("fixture")
    return r


def canon(stdout):
    """The JSON document of a run as text, key order kept, without the one field allowed to differ."""
    doc = json.loads(stdout)
    doc["stats"]["seconds"] = 0
    return json.dumps(doc, indent=1, ensure_ascii=False)


def audit(repo, jobs=None, *args, env=None, command="audit", fmt="json"):
    """(exit code, stdout, stderr, profile counters) of an audit with `--jobs N` (None: no flag)."""
    base = ["audit"] if command == "audit" else ["check", "--all"]
    extra = [] if jobs is None else ["--jobs", str(jobs)]
    proc, prof = run_tool(repo, *base, "--format", fmt, *extra, *args, env=env)
    assert proc.returncode in (0, 1), proc.stderr + proc.stdout
    return proc.returncode, proc.stdout, proc.stderr, prof


def pooled(prof):
    return prof.get("pool_workers", 0) > 0


def finding_paths(stdout):
    return {f["path"] for f in json.loads(stdout)["findings"]}


# ------------------------------------------------------------------------------------------------ 1. the law

@pytest.mark.parametrize("command", ["audit", "check-all"])
def test_json_of_1_2_and_8_jobs_is_byte_identical(big, command):
    cmd = "audit" if command == "audit" else "check"
    out = {}
    for jobs in (1, 2, 8):
        rc, stdout, stderr, prof = audit(big, jobs, command=cmd)
        out[jobs] = (rc, canon(stdout))
        if jobs == 1:
            assert not pooled(prof)
        else:
            assert pooled(prof), (jobs, "the pool did not start", stderr)
            assert prof.get("pool_fallback_files", 0) == 0 and prof.get("pool_unused", 0) == 0, prof
    assert out[1] == out[2] == out[8]
    assert len(json.loads(out[1][1])["findings"]) > 200, "the fixture must hold many findings"


def test_serial_output_does_not_depend_on_the_hash_seed(big):
    seeds = [audit(big, 1, env={"PYTHONHASHSEED": seed})[1] for seed in ("0", "1")]
    assert canon(seeds[0]) == canon(seeds[1])


def test_the_text_header_names_the_jobs_only_when_a_pool_ran(big):
    def header(jobs):
        proc, prof = run_tool(big, "audit", "--color", "never", *(["--jobs", str(jobs)] if jobs else []))
        assert proc.returncode in (0, 1), proc.stderr
        return proc.stdout, prof
    one, prof1 = header(1)
    four, prof4 = header(4)
    assert not pooled(prof1) and pooled(prof4)
    assert not re.search(r"\(\d+ jobs?\)", one)
    m = re.search(r"\((\d+) jobs\)", four)
    assert m and int(m.group(1)) == prof4["pool_workers"]

    def strip(text):
        return re.sub(r"\d+\.\ds", "0.0s", re.sub(r" \(\d+ jobs\)", "", text))
    assert strip(one) == strip(four)


@pytest.mark.parametrize("prov", ["human", "agent"])
def test_every_format_is_the_same_with_one_job_and_four(repo, tmp_path, prov):
    """The format matrix on the audit fixture (every per-file rule, lexer notes, an accepted baseline, an allow entry, a
    generated file). AIGATE_POOL_MIN_FILES=0 starts the pool for a small tree."""
    build(repo, False)
    env = {"AIGATE_PROVENANCE": prov, "AIGATE_POOL_MIN_FILES": "0", "AIGATE_CACHE_DIR": str(tmp_path / "pool-cache")}
    for fmt, flags in (("json", []), ("json", ["-v"]), ("sarif", []), ("github", []), ("agent", [])):
        runs = {}
        for jobs in (1, 4):
            rc, stdout, _err, prof = audit(repo, jobs, "--no-cache", *flags, env=env, fmt=fmt)
            runs[jobs] = (rc, canon(stdout) if fmt == "json" else stdout)
            assert pooled(prof) == (jobs == 4 and prov == "human"), (fmt, flags, jobs, prof)      # an agent's run is one process
        assert runs[1] == runs[4], (fmt, flags)
    assert not (tmp_path / "pool-cache").exists()


# ------------------------------------------------------------------------------------------------ 2. a failing worker loses nothing

FAULT_PATH = "mod/risky001.py"


@pytest.mark.parametrize("fault", ["raise", "crash", "transient"])
def test_a_worker_that_fails_on_one_file_changes_nothing(big, fault):
    """The parent computes the file itself: the output is the one-job output and nothing is dropped."""
    rc1, one, _e1, _p1 = audit(big, 1)
    assert FAULT_PATH in finding_paths(one)
    rc4, four, err, prof = audit(big, 4, env={"AIGATE_TEST_WORKER_FAULT": f"{fault}:{FAULT_PATH}"})
    assert pooled(prof) and prof.get("pool_fallback_files", 0) >= 1, (prof, err)
    assert (rc1, canon(one)) == (rc4, canon(four))


def test_workers_that_raise_everywhere_change_nothing(big):
    rc1, one, _e, _p = audit(big, 1)
    rc4, four, _err, prof = audit(big, 4, env={"AIGATE_TEST_WORKER_FAULT": "raise"})
    assert pooled(prof) and prof["pool_fallback_files"] == prof["pool_files"] > 0
    assert (rc1, canon(one)) == (rc4, canon(four))


def test_a_file_that_fails_in_the_parent_too_is_one_gate_error_like_with_one_job(big):
    """Serial: an exception in a per-file function is one gate.error of its checker, and the checker's other findings are
    dropped. A worker failure only hands the file to the parent, which then fails the same way."""
    driver = ("import sys\n"
              f"sys.path.insert(0, {str(ROOT)!r})\n"
              "import aigate_lite as a\n"
              "orig = a._python_file\n"
              "def boom(ctx, fc):\n"
              "    if fc.path == sys.argv[1]:\n"
              "        raise RuntimeError('boom')\n"
              "    return orig(ctx, fc)\n"
              "a._python_file = boom\n"
              "sys.exit(a.main(sys.argv[2:]))\n")
    got = {}
    for jobs, fault in ((1, ""), (4, "raise")):
        env = {**clean_env(big), "AIGATE_PROFILE": "1", "AIGATE_TEST_WORKER_FAULT": fault}
        proc = subprocess.run([sys.executable, "-c", driver, FAULT_PATH, "audit", "--format", "json", "--jobs", str(jobs)],
                              cwd=big.path, env=env, capture_output=True, text=True, encoding="utf-8")
        assert proc.returncode in (0, 1), proc.stderr
        got[jobs] = canon(proc.stdout)
        errors = [f for f in json.loads(proc.stdout)["findings"] if f["rule"] == "gate.error"]
        assert len(errors) == 1 and "check_python failed: RuntimeError: boom" in errors[0]["message"], errors
    assert got[1] == got[4]


# ------------------------------------------------------------------------------------------------ 3. when no pool starts

def many_text_files(repo, n):
    for i in range(n):
        repo.write(f"docs/note{i:03d}.txt", f"note number {i}\n")


def test_a_staged_change_never_starts_a_pool(repo):
    many_text_files(repo, 100)
    repo.add()
    for staged in (100, 3):
        if staged == 3:
            repo.git("reset", "-q")
            repo.git("add", "docs/note000.txt", "docs/note001.txt", "docs/note002.txt")
        proc, prof = run_tool(repo, "check", "--format", "json", "--jobs", "4", "-v", env={"AIGATE_POOL_MIN_FILES": "0"})
        assert proc.returncode in (0, 1), proc.stderr
        assert not pooled(prof) and "parallel audit" not in proc.stderr, (staged, proc.stderr)


def test_the_pool_starts_at_64_files_to_check_and_not_below(repo):
    many_text_files(repo, 62)
    repo.commit("62 notes and the README: 63 files")
    rc, _out, err, prof = audit(repo, 4, "-v")
    assert not pooled(prof) and "off" in err and "63" in err, (prof, err)
    repo.write("docs/note062.txt", "note number 62\n")
    repo.commit("64 files")
    rc, _out, err, prof = audit(repo, 4, "-v")
    assert pooled(prof) and prof["pool_files"] == 64 and prof["pool_workers"] == 2, (prof, err)   # 32 files per worker


def test_a_small_audit_runs_in_the_pool_when_the_start_threshold_is_lowered(repo):
    repo.write("a.py", "x = 1\n")
    repo.commit("one file")
    assert pooled(audit(repo, 4, env={"AIGATE_POOL_MIN_FILES": "0"})[3])
    assert not pooled(audit(repo, 4)[3])


# ------------------------------------------------------------------------------------------------ 4. person and agent

def tree(path):
    out = {}
    for base, dirs, names in os.walk(path):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            full = os.path.join(base, name)
            out[os.path.relpath(full, path)] = os.stat(full).st_mtime_ns
    return out


def test_an_agent_with_four_jobs_gets_the_one_job_result_and_creates_nothing(big, tmp_path):
    cache = tmp_path / "never-made"
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    env = {"AIGATE_PROVENANCE": "agent", "AIGATE_CACHE_DIR": str(cache), "TMP": str(scratch), "TEMP": str(scratch),
           "TMPDIR": str(scratch)}
    before = tree(big.path)
    rc1, one, _e, prof1 = audit(big, 1, env=env)
    rc4, four, err, prof4 = audit(big, 4, env=env)
    assert not pooled(prof4) and not pooled(prof1), (prof4, err)             # an agent's run is one process
    assert (rc1, canon(one)) == (rc4, canon(four))
    assert prof4.get("cache_hits", 0) == 0 and not cache.exists()
    assert os.listdir(scratch) == [] and tree(big.path) == before


def test_a_worker_is_told_who_is_checked_and_does_not_look_for_itself():
    cfg = aigate.Config(aigate.merge_config({}, []), [], "built-in defaults")
    for provenance in (("agent", "$CLAUDECODE"), ("human", "default")):
        ctx = aigate.Context(None, cfg, [], mode="scan", base=None, head="abc123", provenance=provenance, registry=None,
                             full=True, strict=True, deep=False, label="all")
        got = aigate._worker_context(aigate._pool_loads(aigate._pool_dumps(aigate._pool_init(ctx))))
        assert got.provenance == provenance and got.agent == (provenance[0] == "agent")
        assert (got.full, got.strict, got.deep, got.mode, got.head, got.label) == (True, True, False, "scan", "abc123", "all")
        assert got.registry is None and not got.results.enabled and got.cfg.data == cfg.data
        assert aigate._pool_init(ctx)["room"] > 0


# ------------------------------------------------------------------------------------------------ 5. choosing the number of jobs

def workers_of(prof):
    return prof.get("pool_workers", 0)


def test_one_job_forces_one_process_by_every_route(big, tmp_path):
    assert workers_of(audit(big, 1)[3]) == 0
    assert workers_of(audit(big, None, env={"AIGATE_JOBS": "1"})[3]) == 0
    (tmp_path / "cfg").mkdir()
    repo = GitRepo(tmp_path / "cfg", tmp_path / "cache")
    for rel, text in many_files(120).items():
        repo.write(rel, text)
    repo.write(".aigate/lite.toml", "[gate]\njobs = 1\n")
    repo.commit("fixture")
    assert workers_of(audit(repo, None)[3]) == 0
    assert workers_of(audit(repo, None, env={"AIGATE_JOBS": "3"})[3]) == 3            # the environment beats the config file
    assert workers_of(audit(repo, 2, env={"AIGATE_JOBS": "1"})[3]) == 2               # the flag beats both
    repo.write(".aigate/lite.toml", "[gate]\njobs = 2\n")
    repo.commit("two jobs")
    assert workers_of(audit(repo, None)[3]) == 2
    assert workers_of(audit(repo, None, env={"AIGATE_JOBS": "1"})[3]) == 0


def test_the_number_of_jobs_is_clamped_to_8_and_to_the_work(big):
    _rc, _out, err, prof = audit(big, 64, "-v")
    assert prof["pool_workers"] == 8, (prof, err)
    m = POOL_LINE.search(err)
    assert m and int(m.group(1)) == 8, err
    _rc, _out, err, prof = audit(big, None, env={"AIGATE_JOBS": "99"})
    assert prof["pool_workers"] == 8
    assert audit(big, 4)[3]["pool_workers"] == 4


@pytest.mark.parametrize("value", ["0", "-3", "many", "2.5", ""])
def test_a_bad_jobs_flag_is_an_argument_error(big, value):
    for command in (["audit"], ["check", "--all"]):
        assert run_tool(big, *command, "--jobs", "1")[0].returncode in (0, 1)           # the option exists
        proc, _prof = run_tool(big, *command, "--jobs", value)
        assert proc.returncode == 2 and "--jobs" in proc.stderr and "unrecognized" not in proc.stderr, proc.stderr


def test_a_bad_jobs_environment_variable_is_ignored_with_a_note(big):
    rc, out, err, prof = audit(big, None, env={"AIGATE_JOBS": "lots"})
    assert "AIGATE_JOBS" in err and rc in (0, 1)
    assert canon(out) == canon(audit(big, 1)[1])


@pytest.mark.parametrize("text", ['jobs = 0', 'jobs = "many"', 'jobs = true', 'jobs = 2.5', 'jobs = -1'])
def test_a_bad_jobs_setting_in_the_config_is_reported_and_the_audit_still_runs(repo, text):
    repo.write(".aigate/lite.toml", f"[gate]\n{text}\n")
    repo.write("a.py", "x = 1\n")
    repo.commit("bad jobs")
    _rc, out, _err, _prof = audit(repo, 1)
    bad = [f for f in json.loads(out)["findings"] if f["rule"] == "gate.config_invalid"]
    assert len(bad) == 1 and "gate.jobs" in bad[0]["message"], bad


@pytest.mark.parametrize("text", ['jobs = "auto"', "jobs = 1", "jobs = 8", "jobs = 50"])
def test_a_good_jobs_setting_is_accepted(repo, text):
    repo.write(".aigate/lite.toml", f"[gate]\n{text}\n")
    repo.write("a.py", "x = 1\n")
    repo.commit("jobs")
    assert not [f for f in json.loads(audit(repo, 1)[1])["findings"] if f["rule"] == "gate.config_invalid"]


def test_the_number_of_jobs_is_not_part_of_the_cache_key():
    a = aigate.Config(aigate.merge_config({"gate": {"jobs": 1}}, []), [], "x")
    b = aigate.Config(aigate.merge_config({"gate": {"jobs": 8}}, []), [], "x")
    assert (a["gate"]["jobs"], b["gate"]["jobs"]) == (1, 8)
    ctxs = [aigate.Context(None, c, [], mode="scan", base=None, head=None, provenance=("human", "default"), registry=None)
            for c in (a, b)]
    assert aigate.ResultCache(enabled=False).salt(ctxs[0]) == aigate.ResultCache(enabled=False).salt(ctxs[1])


def test_auto_means_the_usable_cpus_at_most_8():
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    n, source = aigate.resolve_jobs(None, {"jobs": "auto"}, {})
    assert 1 <= n <= min(cpus, 8) and source == "[gate] jobs"
    assert aigate.resolve_jobs(None, {"jobs": 3}, {}) == (3, "[gate] jobs")
    assert aigate.resolve_jobs(None, {"jobs": 3}, {"AIGATE_JOBS": "5"}) == (5, "AIGATE_JOBS")
    assert aigate.resolve_jobs(2, {"jobs": 3}, {"AIGATE_JOBS": "5"}) == (2, "--jobs")
    assert aigate.resolve_jobs(100, {"jobs": 3}, {}) == (8, "--jobs")
    assert aigate.resolve_jobs(None, {"jobs": 3}, {"AIGATE_JOBS": "x"})[0] == 3


# ------------------------------------------------------------------------------------------------ 6. every way of starting the tool

def run_mode(repo, argv, cwd=None, env=None):
    full = {**clean_env(repo), "AIGATE_PROFILE": "1", **(env or {})}
    proc = subprocess.run(argv, cwd=cwd or repo.path, env=full, capture_output=True, text=True, encoding="utf-8")
    prof = {}
    for line in proc.stderr.splitlines():
        if line.startswith("aigate-profile: "):
            prof = json.loads(line[len("aigate-profile: "):])
    assert proc.returncode in (0, 1), proc.stderr
    return canon(proc.stdout), prof, proc.stderr


def test_a_vendored_copy_runs_workers_from_its_own_file(big, tmp_path):
    import shutil
    script = tmp_path / "gate dir" / "aigate_lite.py"                # a space, on purpose
    script.parent.mkdir()
    shutil.copy(SCRIPT, script)
    one = run_mode(big, [sys.executable, str(script), "audit", "--format", "json", "--jobs", "1"])
    four = run_mode(big, [sys.executable, str(script), "audit", "--format", "json", "--jobs", "4"])
    assert pooled(four[1]) and four[1].get("pool_fallback_files", 0) == 0, four[2]
    assert one[0] == four[0]
    assert not (script.parent / "__pycache__").exists()


def test_the_hook_loader_runs_workers(big, tmp_path):
    import shutil
    script = tmp_path / "gate" / "aigate_lite.py"
    script.parent.mkdir()
    shutil.copy(SCRIPT, script)
    cache = tmp_path / "bytecode"
    env = {"AIGATE_CACHE_DIR": str(cache)}
    one = run_mode(big, [sys.executable, "-P", "-c", aigate.HOOK_LOADER, str(script), "audit", "--format", "json", "--jobs", "1"],
                   env=env)
    four = run_mode(big, [sys.executable, "-P", "-c", aigate.HOOK_LOADER, str(script), "audit", "--format", "json", "--jobs", "4"],
                    env=env)
    assert pooled(four[1]) and four[1].get("pool_fallback_files", 0) == 0, four[2]
    assert one[0] == four[0]


def test_python_dash_m_runs_workers(big):
    env = {"PYTHONPATH": str(ROOT)}
    one = run_mode(big, [sys.executable, "-m", "aigate_lite", "audit", "--format", "json", "--jobs", "1"], env=env)
    four = run_mode(big, [sys.executable, "-m", "aigate_lite", "audit", "--format", "json", "--jobs", "4"], env=env)
    assert pooled(four[1]) and four[1].get("pool_fallback_files", 0) == 0, four[2]
    assert one[0] == four[0]


def test_an_installed_package_runs_workers(big, installed_venv):
    argv = [str(installed_venv["py"]), "-m", "aigate_lite", "audit", "--format", "json"]
    one = run_mode(big, [*argv, "--jobs", "1"])
    four = run_mode(big, [*argv, "--jobs", "4"])
    assert pooled(four[1]) and four[1].get("pool_fallback_files", 0) == 0, four[2]
    assert one[0] == four[0]


def test_a_worker_that_runs_another_source_file_is_not_used(big):
    """The parent hashes its own file and the worker hashes its own: a mismatch means one process, same output."""
    driver = ("import sys\n"
              f"sys.path.insert(0, {str(ROOT)!r})\n"
              "import aigate_lite as a\n"
              "a._source_sha = lambda: 'f' * 64\n"
              "sys.exit(a.main(sys.argv[1:]))\n")
    env = {**clean_env(big), "AIGATE_PROFILE": "1"}
    proc = subprocess.run([sys.executable, "-c", driver, "audit", "--format", "json", "--jobs", "4", "-v"], cwd=big.path,
                          env=env, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode in (0, 1), proc.stderr
    prof = json.loads(next(l for l in proc.stderr.splitlines() if l.startswith("aigate-profile: "))[16:])
    assert not pooled(prof) and "parallel audit: off" in proc.stderr and "source" in proc.stderr, proc.stderr
    assert canon(proc.stdout) == canon(audit(big, 1, "-v")[1])


def test_a_planted_module_next_to_a_vendored_script_is_not_imported_by_a_worker(big, tmp_path):
    import shutil
    folder = tmp_path / "vendored"
    folder.mkdir()
    shutil.copy(SCRIPT, folder / "aigate_lite.py")
    marker = tmp_path / "imported-the-planted-module"
    for name in ("json", "subprocess", "tomllib", "concurrent", "pickle"):
        (folder / f"{name}.py").write_text(f"open({str(marker)!r}, 'w').close()\nraise ImportError('planted')\n", encoding="utf-8")
    # the parent runs with -P like the hook loader does (it must not import the planted modules itself)
    run_mode(big, [sys.executable, "-P", str(folder / "aigate_lite.py"), "audit", "--format", "json", "--jobs", "4"])
    assert not marker.exists(), "a worker imported a module from the script's folder"


# ------------------------------------------------------------------------------------------------ 7. the result cache and the pool

def cached_repo(tmp_path, n=120):
    (tmp_path / "cached").mkdir()
    repo = GitRepo(tmp_path / "cached", tmp_path / "unused-cache")
    files = {**many_files(n), ".aigate/lite.toml": OPT_IN}
    for rel, text in files.items():
        repo.write(rel, text)
    repo.commit("fixture")
    return repo


def stored(cache_dir):
    """{key: payload} of every entry in the cache folder (the signature and the time differ between folders)."""
    out = {}
    for path in shard_files(cache_dir):
        with open(path, encoding="utf-8") as fh:
            for key, (_t, _mac, payload) in json.load(fh)["entries"].items():
                out[key] = payload
    return out


def test_cold_and_warm_runs_with_the_pool_equal_the_serial_runs(tmp_path):
    repo = cached_repo(tmp_path)
    a, b = str(tmp_path / "cache-a"), str(tmp_path / "cache-b")
    serial = audit(repo, 1, env={"AIGATE_CACHE_DIR": a})
    cold = audit(repo, 4, env={"AIGATE_CACHE_DIR": b})
    assert pooled(cold[3]) and not pooled(serial[3])
    assert (serial[0], canon(serial[1])) == (cold[0], canon(cold[1]))
    assert stored(a) and stored(a) == stored(b), "the pool stored other entries than one process does"
    warm4 = audit(repo, 4, env={"AIGATE_CACHE_DIR": b})
    warm1 = audit(repo, 1, env={"AIGATE_CACHE_DIR": b})
    assert canon(warm4[1]) == canon(warm1[1]) == canon(serial[1])
    assert warm4[3].get("cache_hits", 0) == warm1[3].get("cache_hits", 0) > 0


def test_an_edit_after_a_warm_run_is_rechecked_in_the_pool_like_in_one_process(tmp_path):
    repo = cached_repo(tmp_path)
    cache = str(tmp_path / "cache")
    audit(repo, 4, env={"AIGATE_CACHE_DIR": cache})
    for i in range(0, 40, 4):
        repo.write(f"mod/clean{i:03d}.py", f"import json\n\n\ndef dump_{i}(x):\n    return json.dumps({{'x': x, 'n': {i}}})\n")
    repo.commit("edit ten files")
    env = {"AIGATE_CACHE_DIR": cache, "AIGATE_POOL_MIN_FILES": "0"}
    copy = str(tmp_path / "cache-copy")
    import shutil
    shutil.copytree(cache, copy)
    four = audit(repo, 4, env=env)
    one = audit(repo, 1, env={"AIGATE_CACHE_DIR": copy})
    assert pooled(four[3]) and four[3]["pool_files"] == len(four[3]["cache_miss_paths"])      # what missed is what was sent
    assert canon(four[1]) == canon(one[1])
    assert four[3]["cache_hits"] == one[3]["cache_hits"] > 0
    assert four[3]["cache_miss_paths"] == one[3]["cache_miss_paths"]
    assert stored(cache) == stored(copy)


# ------------------------------------------------------------------------------------------------ 8. the protocol

def finding_with_every_field():
    return aigate.Finding(rule="security.eval", path="a/b.py", line=7, message="m", action="fix", key="k", hint="h",
                          allowed="why", sensitive=True, legacy_key="lk", base_key="bk", twin=3, human="warn", person_flat=True)


def test_a_finding_crosses_the_protocol_with_every_field():
    fields = dataclasses.fields(aigate.Finding)
    f = finding_with_every_field()
    row = aigate._finding_row(f)
    assert len(row) == len(fields), "a new Finding field must cross the protocol: add it to _finding_row"
    for field in fields:                                # no field is left at its default in the fixture
        default = field.default if field.default is not dataclasses.MISSING else None
        assert getattr(f, field.name) != default, field.name
    back = aigate._finding_from_row(aigate._pool_loads(aigate._pool_dumps(row)))
    assert back == f and dataclasses.asdict(back) == dataclasses.asdict(f)
    assert aigate._finding_from_row(aigate._finding_row(aigate.make("code.todo", "x.py", None, "m"))).line is None


def test_a_file_change_crosses_the_protocol_with_every_field():
    fields = dataclasses.fields(aigate.FileChange)
    fc = aigate.FileChange("new/p.py", "old/p.py", "R", "100755", added={3: "x = 1", 9: "y = 2"}, removed=[(1, "a"), (2, "b")],
                           binary=True, new_spec="HEAD:new/p.py", old_spec="HEAD~1:old/p.py", new_sha="a" * 40, old_sha="b" * 40)
    row = aigate._change_row(fc)
    assert len(row) == len(fields), "a new FileChange field must cross the protocol: add it to _change_row"
    back = aigate._change_from_row(aigate._pool_loads(aigate._pool_dumps(row)))
    assert back == fc and dataclasses.asdict(back) == dataclasses.asdict(fc)
    assert all(getattr(back, f.name) == getattr(fc, f.name) for f in fields)
    assert list(back.added) == [3, 9]                                    # the line order is kept


@pytest.mark.parametrize("preset", list(aigate.PRESET_NAMES))
def test_the_config_of_every_preset_crosses_the_protocol(preset):
    import tomllib
    text = (f'preset = "{preset}"\n[gate]\njobs = 2\n[[allow]]\nrule = "code.todo"\npath = "a/**"\nreason = "x"\n'
            'expires = 2099-12-31\n[[allow]]\nrule = "security.*"\npath = ["b/**"]\nreason = "y"\nexpires = 2099-01-01T10:20:30Z\n')
    problems = []
    data = aigate.merge_config(aigate.apply_preset(tomllib.loads(text), problems), problems)
    aigate.validate_config(data, problems)
    assert data["allow"], problems
    assert aigate._pool_loads(aigate._pool_dumps(data)) == data
    raw = tomllib.loads('d = 2099-12-31\nt = 10:20:30\nz = 2099-01-01T10:20:30Z\nl = 2099-01-01T10:20:30\n')
    assert aigate._pool_loads(aigate._pool_dumps(raw)) == raw
    assert aigate._pool_loads(aigate._pool_dumps({"td": dt.timedelta(days=2), "tz": dt.timezone(dt.timedelta(hours=2))}))


def test_a_message_from_a_worker_cannot_make_the_parent_run_code(tmp_path):
    marker = tmp_path / "ran"

    class Evil:
        def __reduce__(self):
            return (open, (str(marker), "w"))
    for bad in (pickle.dumps(Evil(), protocol=5), pickle.dumps(eval, protocol=5), pickle.dumps(os.system, protocol=5),
                pickle.dumps(subprocess.Popen, protocol=5), pickle.dumps(aigate.Finding, protocol=5),
                pickle.dumps(aigate.Context, protocol=5), pickle.dumps(__import__, protocol=5)):
        with pytest.raises(pickle.UnpicklingError):
            aigate._pool_loads(bad)
    assert not marker.exists()
    assert aigate._pool_loads(aigate._pool_dumps({"a": [1, (2, 3), {4}, b"x", None, 1.5, "é", frozenset({1})]}))


# ------------------------------------------------------------------------------------------------ 9. lexer notes

def test_lexer_notes_come_in_the_same_order_with_one_job_and_four(repo):
    files = {"a/open1.js": "const a = 1; /* never closed\nconst b = 2;\n", "z/open2.js": "const a = 1; /* never closed\nconst b = 3;\n",
             "m/tpl.ts": "const s = `a ${ b ;\nconst t = 1;\n", "b/open3.js": "var q = 'unclosed\nvar r = 1; /* x\n"}
    for i in range(70):
        files[f"n/clean{i:02d}.py"] = f"x = {i}\n"
    for rel, text in files.items():
        repo.write(rel, text)
    repo.commit("notes")
    env = {"AIGATE_POOL_MIN_FILES": "0"}
    docs = {}
    for jobs in (1, 4):
        rc, out, _err, prof = audit(repo, jobs, "-v", env=env)
        docs[jobs] = canon(out)
        assert pooled(prof) == (jobs == 4)
    assert docs[1] == docs[4]
    notes = [n for n in json.loads(docs[1]).get("notes", []) if n.startswith("lang.fallback")]
    assert len(notes) >= 3, notes


# ------------------------------------------------------------------------------------------------ 10. workers write nothing

def test_workers_write_no_file_anywhere(big, tmp_path):
    import shutil
    script = tmp_path / "gate" / "aigate_lite.py"
    script.parent.mkdir()
    shutil.copy(SCRIPT, script)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    cache = tmp_path / "cache-folder"
    env = {"TMP": str(scratch), "TEMP": str(scratch), "TMPDIR": str(scratch), "AIGATE_CACHE_DIR": str(cache)}
    before = (tree(big.path), sorted(os.listdir(script.parent)))
    for who in ("human", "agent"):
        _out, prof, _err = run_mode(big, [sys.executable, str(script), "audit", "--format", "json", "--jobs", "4", "--no-cache"],
                                    env={**env, "AIGATE_PROVENANCE": who})
        assert pooled(prof) == (who == "human")                   # an agent's run is one process
    assert (tree(big.path), sorted(os.listdir(script.parent))) == before
    assert os.listdir(scratch) == [] and not cache.exists()


# ------------------------------------------------------------------------------------------------ 11. Ctrl-C

def alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
        return f'"{pid}"' in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@pytest.mark.serial  # asserts wall-clock limits on the stop; CPU contention from parallel tests would make it flaky
def test_ctrl_c_stops_the_workers_and_exits_130(big):
    driver = ("import signal, sys\n"
              f"sys.path.insert(0, {str(ROOT)!r})\n"
              "import aigate_lite as a\n"
              "signal.signal(signal.SIGINT, signal.default_int_handler)\n"
              "if hasattr(signal, 'SIGBREAK'):\n"
              "    signal.signal(signal.SIGBREAK, signal.default_int_handler)\n"
              "sys.exit(a.main(sys.argv[1:]))\n")
    env = {**clean_env(big), "AIGATE_TEST_WORKER_FAULT": "sleep"}
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
    proc = subprocess.Popen([sys.executable, "-c", driver, "audit", "--format", "json", "--jobs", "4", "-v"], cwd=big.path, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", **flags)
    lines, found = [], threading.Event()

    def pump():
        for line in proc.stderr:
            lines.append(line)
            if POOL_LINE.search(line):
                found.set()
    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        assert found.wait(60), "the pool never started: " + "".join(lines)
        pids = [int(p) for p in POOL_LINE.search("".join(lines)).group(2).replace(",", " ").split()]
        assert pids and all(alive(p) for p in pids)
        started = time.monotonic()
        if os.name == "nt":
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=30) == 130, "".join(lines)
        assert time.monotonic() - started < 20, "the workers were waited for, not stopped"
        deadline = time.monotonic() + 10
        while any(alive(p) for p in pids) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not any(alive(p) for p in pids), "a worker outlived the run"
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdout.close()


# ------------------------------------------------------------------------------------------------ 12. interpreter limits

@pytest.mark.parametrize("limit", [0, 640, 4300])
def test_a_worker_has_the_int_max_str_digits_limit_of_the_parent(repo, limit):
    """`ast.parse` refuses an integer literal above the limit: a worker that kept its own default would judge differently."""
    repo.write("big/short.py", "x = " + "7" * 1000 + "\n")
    repo.write("big/long.py", "x = " + "7" * 5000 + "\n")
    repo.commit("big integers")
    got = {}
    for jobs in (1, 4):
        env = {**clean_env(repo), "AIGATE_PROFILE": "1", "AIGATE_POOL_MIN_FILES": "0"}
        proc = subprocess.run([sys.executable, "-X", f"int_max_str_digits={limit}", str(SCRIPT), "audit", "--format", "json", "--jobs",
                               str(jobs)], cwd=repo.path, env=env, capture_output=True, text=True, encoding="utf-8")
        assert proc.returncode in (0, 1), proc.stderr
        prof = json.loads(next(l for l in proc.stderr.splitlines() if l.startswith("aigate-profile: "))[16:])
        assert pooled(prof) == (jobs == 4) and prof.get("pool_fallback_files", 0) == 0
        got[jobs] = canon(proc.stdout)
    assert got[1] == got[4]
    broken = {f["path"] for f in json.loads(got[1])["findings"] if f["rule"] == "code.syntax_error"}
    expected = {0: set(), 640: {"big/short.py", "big/long.py"}, 4300: {"big/long.py"}}[limit]
    assert broken == expected, (limit, broken)


# ------------------------------------------------------------------------------------------------ 13. doctor

def doctor_jobs(repo, env=None):
    proc = repo.run("doctor", "--offline", "--format", "json", env={"AIGATE_JOBS": "", **(env or {})})
    checks = {c["id"]: c for c in json.loads(proc.stdout)}
    return checks["jobs"]


def test_doctor_reports_the_jobs_and_where_they_come_from(repo):
    assert "1 -> 1 (from default" in doctor_jobs(repo)["detail"], doctor_jobs(repo)
    assert re.search(r"auto -> \d+ \(from AIGATE_JOBS", doctor_jobs(repo, {"AIGATE_JOBS": "auto"})["detail"]), doctor_jobs(repo)
    assert "3 -> 3 (from AIGATE_JOBS)" in doctor_jobs(repo, {"AIGATE_JOBS": "3"})["detail"]
    assert "20 -> 8 (from AIGATE_JOBS)" in doctor_jobs(repo, {"AIGATE_JOBS": "20"})["detail"]
    repo.write(".aigate/lite.toml", "[gate]\njobs = 2\n")
    assert "2 -> 2 (from [gate] jobs)" in doctor_jobs(repo)["detail"]
    assert doctor_jobs(repo)["status"] == "ok"


# ------------------------------------------------------------------------------------------------ the evaluation harness and CI

def test_jobs_compare_mode_accepts_one_training_case(tmp_path):
    """`eval/run.py --jobs-compare 4` runs a case with one job and with four (the pool forced on) and exits 1 on any difference."""
    cases = sorted(p.name for p in (ROOT / "eval" / "corpus").iterdir() if p.name.startswith("seed-py-"))
    assert cases
    proc = subprocess.run([sys.executable, str(ROOT / "eval" / "run.py"), "--jobs-compare", "4", "--case", cases[0], "--jobs", "1"],
                          cwd=ROOT, capture_output=True, text=True, env={**os.environ, "EVAL_CACHE": str(tmp_path / "eval-cache")})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "jobs-compare" in proc.stdout and "0 differences" in proc.stdout


def test_ci_compares_one_job_and_four_next_to_the_cache_comparison():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    steps = re.findall(r"run: (.*eval/run\.py --jobs-compare.*)", text)
    assert len(steps) == 1 and "--jobs-compare 4" in steps[0] and "--update-ratchet" not in steps[0], steps
    assert text.index("--cache-compare") < text.index("--jobs-compare")


# ------------------------------------------------------------------------------------------------ 14. the recursion limit

# The recursion limit counts the whole stack, so a file nested close to it is judged by how deep its caller is. One job must
# stay what it always was (the output of origin/main, byte for byte, whoever calls); a worker gets strictly less room than the
# parent has where a rule runs, and a file on which a worker met a RecursionError (raised or caught) is computed by the parent.

POOL_ENV = {"AIGATE_POOL_MIN_FILES": "0"}
PERF_BLOCK = '[rules]\n"perf.*" = "block"\n'
CONFIGS = {"default": None, "perf-block": PERF_BLOCK}
ELIF_KS = list(range(981, 990))
BINOP_KS = list(range(960, 1000))


def elif_chain(k):
    """A function whose if/elif chain is `k` branches long: a deep AST that the per-file rules walk recursively."""
    return ("import os\n\ndef f(a, cmd):\n    if a == 0:\n        pass\n"
            + "".join(f"    elif a == {i}:\n        eval(cmd)\n" for i in range(1, k)) + "    os.system(cmd)\n")


def binop_chain(k):
    """A `+` chain of k operands inside a loop with a call: a BinOp tree k deep for the performance rules."""
    return ("import db\n\ndef f(items, q):\n    for a in items:\n        z = " + "+".join(["q"] * k)
            + "\n        for b in items:\n            if a == b:\n                db.query(a)\n    return z\n")


NL = chr(10)


def shell_chain(k):
    """An if/elif chain whose branches call a shell and swallow errors: more rules walk each branch than in elif_chain."""
    head = "import subprocess" + NL*2 + "def f(a, cmd):" + NL + "    if a == 0:" + NL + "        pass" + NL
    branch = ("    elif a == {i}:" + NL + "        try:" + NL + "            subprocess.call(cmd, shell=True)" + NL
              + "        except Exception:" + NL + "            pass" + NL)
    return head + "".join(branch.format(i=i) for i in range(1, k // 3)) + "    return 1" + NL


@pytest.fixture(scope="module")
def ref_script(tmp_path_factory):
    """The gate as origin/main has it (the committed file when there is no origin/main), written to a folder of its own."""
    for rev in ("origin/main", "HEAD"):
        shown = subprocess.run(["git", "show", f"{rev}:aigate_lite.py"], cwd=ROOT, capture_output=True)
        if shown.returncode == 0:
            break
    else:
        pytest.fail("neither origin/main nor HEAD has aigate_lite.py to compare with")
    folder = tmp_path_factory.mktemp("origin-main")
    (folder / "aigate_lite.py").write_bytes(shown.stdout)
    return folder / "aigate_lite.py"


def make_repo(tmp_path, config, name="deep"):
    (tmp_path / name).mkdir()
    r = GitRepo(tmp_path / name, tmp_path / (name + "-cache"))
    r.write("README.md", "# demo\n")
    if config:
        r.write(".aigate/lite.toml", config)
    r.commit("init")
    return r


def run_script(script, repo, who, command, *extra, env=None, module=False):
    """(exit code, canonical JSON, stderr, profile) of one run of a gate script; command is audit, check-all or staged.
    `module`: started as `python -m aigate_lite` with the script's folder on the path (runpy's frames are below the program)."""
    args = {"audit": ["audit"], "check-all": ["check", "--all"], "staged": ["check"]}[command]
    full = {**clean_env(repo), "AIGATE_PROFILE": "1", "AIGATE_PROVENANCE": who, **(env or {})}
    if module:
        full["PYTHONPATH"] = str(Path(script).parent)
    proc = subprocess.run([sys.executable, *(["-m", "aigate_lite"] if module else [str(script)]), *args, "--format", "json", "--offline", "--no-cache", *extra],
                          cwd=repo.path, env=full, capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode in (0, 1), proc.stderr
    prof = {}
    for line in proc.stderr.splitlines():
        if line.startswith("aigate-profile: "):
            prof = json.loads(line[len("aigate-profile: "):])
    return proc.returncode, canon(proc.stdout), proc.stderr, prof


def stage_or_commit(repo, command, label):
    repo.add()
    if command != "staged":
        repo.commit(label)


@pytest.mark.parametrize("config", list(CONFIGS))
@pytest.mark.parametrize("command", ["audit", "check-all", "staged"])
@pytest.mark.parametrize("who", ["human", "agent"])
def test_one_job_is_what_origin_main_prints_on_an_if_elif_chain(tmp_path, ref_script, who, command, config):
    """Near the recursion limit the answer of one job is the answer of origin/main (a gate.error, or not), for the three
    commands, a person and an agent, also with every perf rule set to block."""
    repo = make_repo(tmp_path, CONFIGS[config])
    for k in ELIF_KS:
        repo.write("m.py", elif_chain(k))
        stage_or_commit(repo, command, f"k={k}")
        want = run_script(ref_script, repo, who, command)[:2]
        for flags in ((), ("--jobs", "1"), ("--jobs", "4")) if command == "check-all" else ((), ("--jobs", "1")):
            got = run_script(SCRIPT, repo, who, command, *flags, env=POOL_ENV)
            assert got[:2] == want, f"{who} {command} {config}: a chain of {k} branches with {flags or 'no jobs flag'} differs from origin/main"
            assert not pooled(got[3]) or who == "human"


@pytest.mark.parametrize("config", list(CONFIGS))
@pytest.mark.parametrize("command", ["audit", "check-all", "staged"])
@pytest.mark.parametrize("who", ["human", "agent"])
def test_one_job_is_what_origin_main_prints_on_a_plus_chain(tmp_path, ref_script, who, command, config):
    repo = make_repo(tmp_path, CONFIGS[config])
    for k in BINOP_KS:
        repo.write(f"binop/b{k}.py", binop_chain(k))
    stage_or_commit(repo, command, "chains")
    want = run_script(ref_script, repo, who, command)[:2]
    for flags in ((), ("--jobs", "1"), ("--jobs", "4")) if command == "check-all" else ((), ("--jobs", "1")):
        got = run_script(SCRIPT, repo, who, command, *flags, env=POOL_ENV)
        assert got[:2] == want, f"{who} {command} {config}: + chains with {flags or 'no jobs flag'} differ from origin/main"


def sweep_pool_equals_serial_and_origin(tmp_path, ref_script, make_files, module=False):
    """Person, audit, one job against four against origin/main for every file set. Returns the pool_fallback_files seen."""
    repo = make_repo(tmp_path, None)
    fallbacks = []
    for files in make_files:
        for rel in [p for p in os.listdir(repo.path) if p.endswith(".py")]:
            os.remove(repo.path / rel)
        for rel, text in files.items():
            repo.write(rel, text)
        repo.commit("next")
        want = run_script(ref_script, repo, "human", "audit", module=module)[:2]
        one = run_script(SCRIPT, repo, "human", "audit", "--jobs", "1", module=module)
        four = run_script(SCRIPT, repo, "human", "audit", "--jobs", "4", env=POOL_ENV, module=module)
        assert one[:2] == want and four[:2] == want, f"{sorted(files)}: one job, four jobs and origin/main differ"
        assert pooled(four[3]), four[2]
        fallbacks.append(four[3].get("pool_fallback_files", 0))
    return fallbacks


def test_a_pool_gives_the_serial_answer_on_if_elif_chains_across_the_limit(tmp_path, ref_script):
    fallbacks = sweep_pool_equals_serial_and_origin(tmp_path, ref_script, [{"m.py": elif_chain(k)} for k in ELIF_KS])
    assert fallbacks[-1] > 0, "a chain this deep must have been handed back to the parent by the worker"


def test_a_pool_gives_the_serial_answer_on_plus_chains_across_the_limit(tmp_path, ref_script):
    fallbacks = sweep_pool_equals_serial_and_origin(tmp_path, ref_script, [{f"b{k}.py": binop_chain(k) for k in BINOP_KS}])
    assert fallbacks[-1] > 0, fallbacks


def test_a_pool_gives_the_serial_answer_on_chains_of_try_blocks_across_the_limit(tmp_path, ref_script):
    fallbacks = sweep_pool_equals_serial_and_origin(tmp_path, ref_script, [{"m.py": shell_chain(k)} for k in range(2800, 3100, 25)])
    assert max(fallbacks) > 0, fallbacks


def test_a_pool_started_with_the_python_dash_m_launch_gives_the_serial_answer_near_the_limit(tmp_path, ref_script):
    """`python -m aigate_lite` (runpy: frames of its own below the program, and on 3.11 C frames that count too)."""
    fallbacks = sweep_pool_equals_serial_and_origin(tmp_path, ref_script, [{"m.py": elif_chain(k)} for k in range(982, 990)],
                                                    module=True)
    assert max(fallbacks) > 0


def find_python(minor):
    """A command line for another Python 3.<minor> on this machine, or None."""
    candidates = [[f"python3.{minor}"], ["py", f"-3.{minor}"]]
    try:                                                   # the Windows launcher lists the interpreters it knows
        listing = subprocess.run(["py", "-0p"], capture_output=True, text=True).stdout
    except OSError:
        listing = ""
    for line in listing.splitlines():
        if f"3.{minor}" in line and line.strip().lower().endswith("python.exe"):
            candidates.append([line.split(None, 1)[-1].strip().split("  ")[-1].strip()])
    for cmd in candidates:
        try:
            got = subprocess.run([*cmd, "-c", "import sys; print(sys.version_info[:2] == (3, %d))" % minor], capture_output=True,
                                 text=True)
        except OSError:
            continue
        if got.returncode == 0 and got.stdout.strip() == "True":
            return cmd
    return None


@pytest.mark.parametrize("minor", [11, 13, 14])
def test_another_python_gives_the_serial_answer_near_the_limit(tmp_path, ref_script, minor):
    """3.11 counts C frames in the recursion depth. Runs only where that interpreter is installed (CI's matrix runs the
    whole file on each of its Pythons anyway)."""
    cmd = find_python(minor)
    if cmd is None:
        pytest.skip(f"no Python 3.{minor} on this machine")
    repo = make_repo(tmp_path, None)
    for k in range(980, 992):
        repo.write("m.py", elif_chain(k))
        repo.commit(f"k={k}")
        got = {}
        for name, folder, flags in (("ref", ref_script.parent, []), ("one", ROOT, ["--jobs", "1"]), ("four", ROOT, ["--jobs", "4"])):
            env = {**clean_env(repo), "AIGATE_PROVENANCE": "human", "AIGATE_PROFILE": "1", "PYTHONPATH": str(folder),
                   "AIGATE_POOL_MIN_FILES": "0"}
            argv = [*cmd, "-m", "aigate_lite", "audit", "--format", "json", "--offline", "--no-cache", *flags]
            proc = subprocess.run(argv, cwd=repo.path, env=env, capture_output=True, text=True, encoding="utf-8")
            assert proc.returncode in (0, 1), proc.stderr
            got[name] = canon(proc.stdout)
        assert got["one"] == got["ref"] and got["four"] == got["ref"], f"Python 3.{minor}: a chain of {k} branches differs"


DEEPER = ("import sys\n"
          "sys.path.insert(0, sys.argv[1])\n"
          "import aigate_lite as a\n"
          "def below(n):\n"
          "    return below(n - 1) if n else a.main(sys.argv[3:])\n"
          "sys.exit(below(int(sys.argv[2])))\n")


def test_a_deeper_caller_changes_nothing_that_one_job_prints_in_origin_main_and_a_pool_agrees(tmp_path, ref_script):
    """The same audit called from a stack 0, 40 and 150 frames deeper than the command line's: one job prints what origin/main
    prints from that same depth, and a pool prints it too (the file near the limit goes back to the parent)."""
    repo = make_repo(tmp_path, None)
    for k in (981, 984, 986, 988):
        repo.write("m.py", elif_chain(k))
        repo.commit(f"k={k}")
        for extra in (0, 40, 150):
            def call(folder, *flags):
                env = {**clean_env(repo), "AIGATE_PROVENANCE": "human", "AIGATE_POOL_MIN_FILES": "0"}
                proc = subprocess.run([sys.executable, "-c", DEEPER, str(folder), str(extra), "audit", "--format", "json",
                                       "--offline", "--no-cache", *flags], cwd=repo.path, env=env, capture_output=True,
                                      text=True, encoding="utf-8")
                assert proc.returncode in (0, 1), proc.stderr
                return canon(proc.stdout)
            want = call(ref_script.parent)
            assert call(ROOT, "--jobs", "1") == want, f"k={k}, {extra} frames deeper: one job differs from origin/main"
            assert call(ROOT, "--jobs", "4") == want, f"k={k}, {extra} frames deeper: four jobs differ from origin/main"


def test_every_handler_of_a_recursion_error_tells_the_worker():
    """A RecursionError that a rule catches and goes on from is a result that depends on the room it had: the worker must
    learn of it (it hands the file to the parent). Every `except` that names RecursionError starts by calling the hook."""
    import ast
    tree = ast.parse((ROOT / "aigate_lite.py").read_text(encoding="utf-8"))
    probe = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_probe_room")
    measuring = {id(n) for n in ast.walk(probe)}                 # the probe catches the error it provokes: not a hit
    handlers = [n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.type is not None
                and "RecursionError" in ast.dump(n.type) and id(n) not in measuring]
    assert len(handlers) >= 20
    bad = [n.lineno for n in handlers if not (isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Call)
                                              and getattr(n.body[0].value.func, "id", "") == "_recursion_hit")]
    assert not bad, f"handlers of RecursionError that do not call _recursion_hit() first: lines {bad}"


def test_the_hook_counts_a_recursion_error_and_nothing_else_that_the_same_handler_catches():
    """Handlers such as `except (SyntaxError, RecursionError)` run for every member of the tuple: only a RecursionError is a
    reason to hand the file back to the parent."""
    before = aigate.RECURSION_HITS[0]
    for error in (ValueError("x"), SyntaxError("y"), MemoryError()):
        try:
            raise error
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            aigate._recursion_hit()
    assert aigate.RECURSION_HITS[0] == before
    try:
        raise RecursionError("deep")
    except (ValueError, RecursionError):
        aigate._recursion_hit()
    assert aigate.RECURSION_HITS[0] == before + 1


def test_a_worker_runs_every_rule_with_the_room_it_was_given_and_the_limit_comes_back():
    before = sys.getrecursionlimit()
    for room in (150, 400, 800):
        got = aigate._with_room(room, aigate._probe_room)
        assert abs(got - room) <= 6, (room, got)
        assert sys.getrecursionlimit() == before


def test_the_room_a_worker_gets_is_less_than_the_room_the_parent_has_where_the_rules_run():
    cfg = aigate.Config(aigate.merge_config({}, []), [], "built-in defaults")
    ctx = aigate.Context(None, cfg, [], mode="scan", base=None, head="abc123", provenance=("human", "default"), registry=None,
                         full=True, strict=True, deep=False, label="all")
    here = aigate._probe_room()
    room = aigate._pool_init(ctx)["room"]
    assert 0 < room <= here - 100, (room, here)


@pytest.mark.parametrize("flags", [["--jobs", "8"], []])
def test_an_agent_never_starts_a_pool(big, flags):
    """Whatever --jobs, AIGATE_JOBS or the config say, an agent's run is one process (with a reason under -v)."""
    env = {"AIGATE_PROVENANCE": "agent", "AIGATE_POOL_MIN_FILES": "0", "AIGATE_JOBS": "" if flags else "8"}
    rc1, one, _e, prof1 = audit(big, 1, "-v", env=env)
    rc8, eight, err, prof8 = audit(big, None, "-v", *flags, env=env)
    assert not pooled(prof1) and not pooled(prof8) and prof8.get("pool_files", 0) == 0, (prof8, err)
    assert "AI agent" in err and "workers" not in err, err
    assert (rc1, canon(one)) == (rc8, canon(eight))


def test_an_agent_never_starts_a_pool_from_the_config_either(repo):
    for rel, text in many_files(120).items():
        repo.write(rel, text)
    repo.write(".aigate/lite.toml", "[gate]\njobs = 8\n")
    repo.commit("fixture")
    _rc, _out, err, prof = audit(repo, None, "-v", env={"AIGATE_PROVENANCE": "agent", "AIGATE_POOL_MIN_FILES": "0"})
    assert not pooled(prof) and "AI agent" in err, (prof, err)
    assert pooled(audit(repo, None, env={"AIGATE_PROVENANCE": "human"})[3])


def test_the_default_is_one_job_and_a_pool_is_opt_in(big, tmp_path):
    assert aigate.DEFAULT_CONFIG["gate"]["jobs"] == 1
    assert not pooled(audit(big, None)[3])
    assert aigate.resolve_jobs(None, {}, {}) == (1, "default")
    assert pooled(audit(big, 4)[3]) and pooled(audit(big, None, env={"AIGATE_JOBS": "3"})[3])
    (tmp_path / "opt").mkdir()
    repo = GitRepo(tmp_path / "opt", tmp_path / "cache")
    for rel, text in many_files(120).items():
        repo.write(rel, text)
    repo.write(".aigate/lite.toml", '[gate]\njobs = "auto"\n')
    repo.commit("fixture")
    assert pooled(audit(repo, None)[3])                                  # "auto" is still a valid opt-in
    assert not pooled(audit(repo, 1)[3])


# ------------------------------------------------------------------------------------------------ 15. a worker never outlives its parent

@pytest.mark.serial  # asserts a wall-clock limit on how fast the workers go away; parallel tests would make it flaky
def test_a_stuck_worker_exits_when_the_parent_is_killed(big):
    driver = ("import sys\n"
              f"sys.path.insert(0, {str(ROOT)!r})\n"
              "import aigate_lite as a\n"
              "sys.exit(a.main(sys.argv[1:]))\n")
    env = {**clean_env(big), "AIGATE_TEST_WORKER_FAULT": "sleep"}
    proc = subprocess.Popen([sys.executable, "-c", driver, "audit", "--format", "json", "--jobs", "4", "-v"], cwd=big.path, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    lines, found = [], threading.Event()

    def pump():
        for line in proc.stderr:
            lines.append(line)
            if POOL_LINE.search(line):
                found.set()
    threading.Thread(target=pump, daemon=True).start()
    pids = []
    try:
        assert found.wait(60), "the pool never started: " + "".join(lines)
        pids = [int(p) for p in POOL_LINE.search("".join(lines)).group(2).replace(",", " ").split()]
        assert pids and all(alive(p) for p in pids)
        time.sleep(1)                                        # every worker is inside a file by now (it sleeps there)
        proc.kill()                                          # no chance to close a pipe or send a signal: the parent is just gone
        proc.wait()
        deadline = time.monotonic() + 15
        while any(alive(p) for p in pids) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not any(alive(p) for p in pids), "a worker outlived its killed parent"
    finally:
        for p in pids:
            if alive(p):
                (subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True) if os.name == "nt"
                 else os.kill(p, signal.SIGKILL))
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdout.close()


# ------------------------------------------------------------------------------------------------ 16. what the parent reads

def test_the_pool_reads_no_blob_that_one_job_does_not_read(tmp_path):
    """The parent reads the files' bytes for the workers while they start; a documentation, text or data file whose only
    per-file rules look at the added lines must not be read at all (one job never reads it)."""
    (tmp_path / "repo").mkdir()
    r = GitRepo(tmp_path / "repo", tmp_path / "cache")
    r.write("README.md", "# demo\n")
    for rel, text in many_files(120).items():
        r.write(rel, text)
    for i in range(40):
        r.write(f"docs/page{i:02d}.md", f"# page {i}\n\nSome words about item {i}.\n")
        r.write(f"data/set{i:02d}.txt", f"row {i}\n")
        r.write(f"ci/job{i:02d}.yml", f"name: job{i}\non: push\n")
    r.commit("fixture")
    reads = {}
    for jobs in (1, 4):
        rc, _out, _err, prof = audit(r, jobs, "--offline", "--no-cache", env={"AIGATE_POOL_MIN_FILES": "0"})
        reads[jobs] = prof["blobs_read"]
        assert pooled(prof) == (jobs == 4)
        if jobs == 4:
            assert prof.get("pool_fallback_files", 0) == 0, prof
    assert reads[4] == reads[1], reads


def test_the_queue_of_batches_for_the_workers_is_bounded(big, tmp_path):
    """Reading the files must not run ahead of the workers without limit (every queued batch holds file bytes)."""
    driver = ("import sys\n"
              f"sys.path.insert(0, {str(ROOT)!r})\n"
              "import aigate_lite as a\n"
              "seen = []\n"
              "init = a._Pool.__init__\n"
              "def spy(self, *args, **kw):\n"
              "    init(self, *args, **kw)\n"
              "    seen.append((self.queue.maxsize, self.n))\n"
              "a._Pool.__init__ = spy\n"
              "code = a.main(sys.argv[1:])\n"
              "print('QUEUE', seen, file=sys.stderr)\n"
              "sys.exit(code)\n")
    proc = subprocess.run([sys.executable, "-c", driver, "audit", "--format", "json", "--jobs", "4", "--no-cache", "--offline"],
                          cwd=big.path, env=clean_env(big), capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode in (0, 1), proc.stderr
    line = [l for l in proc.stderr.splitlines() if l.startswith("QUEUE ")]
    assert line, proc.stderr
    (maxsize, workers), = ast.literal_eval(line[0][6:])
    assert 0 < maxsize <= workers * 8, (maxsize, workers)
