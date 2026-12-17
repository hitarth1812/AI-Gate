"""Hook integrity: `setup`/`install` record the hooks they wrote (and, vendored, the gate) in a signed plain-text file in the
common git directory (`<common dir>/aigate/installed`); every hook run checks every recorded hook, `doctor` reports them,
and a vendored gate that changed runs only after a person approved it (`trust --gate`). Real git, real hooks, temporary
repositories and an isolated cache folder (the signing key lives there, never in a real one).

What these tests pin: a deleted or edited hook is a person's FIX and an agent's BLOCK; the vendored gate does not run
before it is approved; an agent can neither record nor approve; and nothing here makes an agent's result softer than a
person's or a person's softer than before."""
import hashlib
import hmac
import json
import os
import shutil
import stat
import subprocess
import sys

import pytest

from conftest import SCRIPT, aigate
from test_bytecode_cache import posix_only
from test_hooks import SH, needs_sh
from trailer_helpers import CLEAN, ci_json, env as person_env

ZERO = "0" * 40
AGENT = {"CLAUDECODE": "1"}
MODES = {"vendored": ["--vendor"], "installed": ["--mode", "installed"], "path": []}
MARK = "# aigate-lite integrity: recorded"


# ---------------------------------------------------------------------------------------------------- helpers

def hooks_dir(repo):
    return repo.path / ".git" / "hooks"


def record_path(repo):
    return repo.path / ".git" / "aigate" / "installed"


def cache_dir(repo):
    return repo.path.parent / "cache"


def as_agent(repo, **extra):
    return person_env(repo, **{**AGENT, **extra})


def push_stdin(repo):
    head = repo.git("rev-parse", "HEAD").stdout.strip()
    return f"refs/heads/main {head} refs/heads/main {ZERO}\n"


def run_json(repo, *args, env=None, input=None, cwd=None):
    """(parsed JSON, process) of `aigate_lite.py check --format json ...`."""
    full = {**repo.env, **(env if env is not None else person_env(repo))}
    if cwd is None:
        proc = repo.run("check", "--offline", "--format", "json", *args, env=full, input=input)
    else:
        proc = subprocess.run([sys.executable, str(SCRIPT), "check", "--offline", "--format", "json", *args], cwd=cwd, env=full,
                              capture_output=True, text=True, input=input)
    assert proc.returncode in (0, 1), proc.stdout + proc.stderr
    return json.loads(proc.stdout), proc


def staged(repo, env=None, **kw):
    stage_one(repo)
    return run_json(repo, "--staged", env=env, **kw)


def stage_one(repo, name="a.py", text=CLEAN):
    repo.write(name, text)
    repo.git("add", name)


def pushed(repo, env=None):
    return run_json(repo, "--push", "--remote", "origin", env=env, input=push_stdin(repo))


def integrity(data):
    return [(f["rule"], f["path"], f["action"]) for f in data["findings"] if f["rule"] in ("gate.hook_missing", "gate.hook_modified")]


def install_in(repo, mode, *extra):
    proc = repo.run("install", *MODES[mode], *extra, env=person_env(repo))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert record_path(repo).exists(), "install wrote no integrity record"
    return proc


def doctor_row(repo, env=None):
    proc = repo.run("doctor", "--offline", "--format", "json", env=env if env is not None else person_env(repo))
    rows = {r["id"]: r for r in json.loads(proc.stdout)}
    return rows["hooks.integrity"], proc


def append(path, text):
    with open(path, "ab") as fh:
        fh.write(text.encode("utf-8"))


def sentinel_append(sentinel):
    return f'\nopen({str(sentinel)!r}, "w").write("ran")\n'


def vendored_commit(repo, tmp_path, name="a.py", **extra):
    """A real `git commit` of one clean file through the installed hooks; the process is returned, never raised."""
    repo.write(name, CLEAN)
    repo.git("add", name)
    return repo.git("commit", "-q", "-m", "change", env=person_env(repo, **extra), check=False)


def gate_line(repo):
    return next(ln for ln in (hooks_dir(repo) / "pre-commit").read_text(encoding="utf-8").splitlines() if ln.startswith("GATE_OK="))


def tamper_vendored(repo, sentinel):
    append(repo.path / ".aigate" / "aigate_lite.py", sentinel_append(sentinel))


# ---------------------------------------------------------------------------------------------------- 1-3: the hooks

def test_a_deleted_pre_commit_is_reported_at_push_person_fix_agent_block(repo):
    install_in(repo, "path")
    (hooks_dir(repo) / "pre-commit").unlink()
    person, proc = pushed(repo)
    assert integrity(person) == [("gate.hook_missing", "(hook pre-commit)", "fix")] and proc.returncode == 1
    assert "pre-commit" in [f for f in person["findings"] if f["rule"] == "gate.hook_missing"][0]["message"]
    agent, proc = pushed(repo, env=as_agent(repo))
    assert integrity(agent) == [("gate.hook_missing", "(hook pre-commit)", "block")] and agent["verdict"] == "block"
    assert proc.returncode == 1


@pytest.mark.parametrize("mode", sorted(MODES))
def test_an_edited_pre_push_is_reported_by_the_pre_commit_check_in_every_mode(repo, mode):
    install_in(repo, mode)
    clean, _ = staged(repo)
    assert integrity(clean) == []
    append(hooks_dir(repo) / "pre-push", "\necho extra\n")
    person, proc = run_json(repo, "--staged")
    assert integrity(person) == [("gate.hook_modified", "(hook pre-push)", "fix")] and proc.returncode == 1
    agent, proc = run_json(repo, "--staged", env=as_agent(repo))
    assert integrity(agent) == [("gate.hook_modified", "(hook pre-push)", "block")] and proc.returncode == 1


def test_the_findings_render_when_nothing_is_staged_and_when_nothing_is_pushed(repo):
    install_in(repo, "path")
    append(hooks_dir(repo) / "pre-push", "\necho extra\n")
    person, proc = run_json(repo, "--staged")                      # nothing staged: the early exit still reports
    assert integrity(person) == [("gate.hook_modified", "(hook pre-push)", "fix")] and proc.returncode == 1
    text = repo.run("check", "--staged", "--offline", "--color", "never", env=person_env(repo))
    assert text.returncode == 1 and "gate.hook_modified" in text.stdout + text.stderr
    agent, proc = run_json(repo, "--staged", env=as_agent(repo))
    assert integrity(agent) == [("gate.hook_modified", "(hook pre-push)", "block")] and proc.returncode == 1
    empty_push, proc = run_json(repo, "--push", "--remote", "origin", input="")   # no refs: `nothing to check` before
    assert integrity(empty_push) == [("gate.hook_modified", "(hook pre-push)", "fix")] and proc.returncode == 1


def test_the_own_pre_commit_is_checked_even_with_aigate_skip(repo):
    install_in(repo, "path")
    stage_one(repo)
    skipped = repo.run("check", "--staged", "--offline", env=person_env(repo, AIGATE_SKIP="1"))
    assert skipped.returncode == 0 and "skipped (AIGATE_SKIP=1)" in skipped.stdout          # intact hooks: skipped as before
    append(hooks_dir(repo) / "pre-commit", "\nexit 0\n")
    data, proc = run_json(repo, "--staged", env=person_env(repo, AIGATE_SKIP="1"))
    assert integrity(data) == [("gate.hook_modified", "(hook pre-commit)", "fix")] and proc.returncode == 1
    agent, proc = run_json(repo, "--staged", env=as_agent(repo, AIGATE_SKIP="1"))
    assert integrity(agent) == [("gate.hook_modified", "(hook pre-commit)", "block")] and proc.returncode == 1


@posix_only
def test_a_hook_that_lost_its_exec_bit_is_modified(repo):
    install_in(repo, "path")
    hook = hooks_dir(repo) / "pre-push"
    hook.chmod(hook.stat().st_mode & ~(stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
    data, proc = staged(repo)
    [row] = [f for f in data["findings"] if f["rule"] == "gate.hook_modified"]
    assert row["path"] == "(hook pre-push)" and "executable" in row["message"] and proc.returncode == 1


# ---------------------------------------------------------------------------------------------------- 4: doctor

def test_doctor_reports_gone_and_edited_hooks_and_is_ok_again_after_setup(repo):
    install_in(repo, "vendored")
    row, _ = doctor_row(repo)
    assert row["status"] == "ok", row
    (hooks_dir(repo) / "pre-push").unlink()
    row, proc = doctor_row(repo)
    assert row["status"] == "fail" and "pre-push" in row["detail"] and proc.returncode == 1
    assert "setup" in row["fix"]
    assert repo.run("setup", "--vendor", env=person_env(repo)).returncode == 0
    append(hooks_dir(repo) / "pre-commit", "\necho edited\n")
    row, _ = doctor_row(repo)
    assert row["status"] == "fail" and "pre-commit" in row["detail"]
    assert repo.run("setup", "--vendor", env=person_env(repo)).returncode == 0
    row, _ = doctor_row(repo)
    assert row["status"] == "ok", row


def test_doctor_fails_when_the_vendored_gate_is_not_approved_and_when_hooks_path_moved(repo):
    install_in(repo, "vendored")
    tamper_vendored(repo, repo.path.parent / "sentinel")
    row, _ = doctor_row(repo)
    assert row["status"] == "fail" and "trust --gate" in row["fix"]
    assert repo.run("trust", "--gate", env=person_env(repo)).returncode == 0
    assert doctor_row(repo)[0]["status"] == "ok"
    repo.git("config", "core.hooksPath", "elsewhere")
    row, _ = doctor_row(repo)
    assert row["status"] == "fail" and "core.hooksPath" in row["detail"]


# ---------------------------------------------------------------------------------------------------- 5: the vendored gate

@needs_sh
def test_a_changed_vendored_gate_stops_the_commit_before_the_script_runs(repo, tmp_path):
    install_in(repo, "vendored")
    sentinel = tmp_path / "sentinel"
    assert vendored_commit(repo, tmp_path, "ok.py").returncode == 0                        # approved at install: runs
    tamper_vendored(repo, sentinel)
    proc = vendored_commit(repo, tmp_path, "b.py")
    assert proc.returncode != 0 and not sentinel.exists()
    text = proc.stdout + proc.stderr
    assert "changed since it was approved" in text and "aigate-lite trust --gate" in text
    assert "python .aigate/aigate_lite.py trust --gate" in text and "review" in text
    approve = repo.run("trust", "--gate", env=person_env(repo))
    assert approve.returncode == 0, approve.stdout + approve.stderr
    assert vendored_commit(repo, tmp_path, "c.py").returncode == 0 and sentinel.exists()    # approved: it runs


def test_trust_gate_is_a_persons_decision_and_an_agent_cannot_approve(repo, tmp_path):
    install_in(repo, "vendored")
    tamper_vendored(repo, tmp_path / "sentinel")
    before = {k: (hooks_dir(repo) / k).read_bytes() for k in ("pre-commit", "pre-push", "commit-msg")}
    rec = record_path(repo).read_bytes()
    for env in (AGENT, {"AIGATE_PROVENANCE": "agent"}):
        proc = repo.run("trust", "--gate", env=env)
        assert proc.returncode == 1 and "AI agent" in proc.stderr
    assert {k: (hooks_dir(repo) / k).read_bytes() for k in before} == before and record_path(repo).read_bytes() == rec
    proc = repo.run("trust", "--gate", env=person_env(repo))
    assert proc.returncode == 0 and "approved" in proc.stdout
    assert (hooks_dir(repo) / "pre-commit").read_bytes() != before["pre-commit"]
    assert len(gate_line(repo).split("'")[1].split()) == 2                              # the old approval is kept: newest first
    assert repo.run("trust", "--gate", env=person_env(repo)).returncode == 0           # again: nothing new to add
    assert len(gate_line(repo).split("'")[1].split()) == 2
    assert doctor_row(repo)[0]["status"] == "ok"


def test_trust_gate_without_a_vendored_gate_says_so(repo):
    install_in(repo, "path")
    proc = repo.run("trust", "--gate", env=person_env(repo))
    assert proc.returncode == 0 and "vendored" in proc.stdout


def test_crlf_in_the_hooks_and_the_vendored_gate_is_no_false_alarm(repo, tmp_path):
    install_in(repo, "vendored")
    for kind in ("pre-commit", "pre-push", "commit-msg"):
        hook = hooks_dir(repo) / kind
        hook.write_bytes(hook.read_bytes().replace(b"\n", b"\r\n"))
    gate = repo.path / ".aigate" / "aigate_lite.py"
    gate.write_bytes(gate.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))    # what autocrlf checks out
    data, proc = staged(repo)
    assert integrity(data) == [] and proc.returncode == 0
    assert doctor_row(repo)[0]["status"] == "ok"


# ---------------------------------------------------------------------------------------------------- 6: older hooks, managers

def forget_the_record(repo):
    """What a 0.8 install left behind: hooks without the integrity marker, no record."""
    for kind in ("pre-commit", "pre-push", "commit-msg"):
        hook = hooks_dir(repo) / kind
        if hook.exists():
            hook.write_text(hook.read_text(encoding="utf-8").replace(MARK + "\n", ""), encoding="utf-8", newline="\n")
    record_path(repo).unlink()


def test_setup_over_08_hooks_records_them_without_a_false_alarm(repo):
    install_in(repo, "vendored")
    forget_the_record(repo)
    data, proc = staged(repo)
    assert integrity(data) == [] and proc.returncode == 0
    row, _ = doctor_row(repo)
    assert row["status"] == "warn" and "no record" in row["detail"] and "setup" in row["fix"]
    assert repo.run("setup", "--vendor", env=person_env(repo)).returncode == 0
    assert record_path(repo).exists() and MARK in (hooks_dir(repo) / "pre-commit").read_text(encoding="utf-8")
    assert integrity(run_json(repo, "--staged")[0]) == [] and doctor_row(repo)[0]["status"] == "ok"


def test_old_unmarked_hooks_are_unchecked_for_a_person_and_an_agent_is_told_to_ask(repo):
    install_in(repo, "path")
    forget_the_record(repo)
    append(hooks_dir(repo) / "pre-push", "\necho edited\n")                  # nothing was recorded, so nothing can differ
    stage_one(repo)
    person, p1 = run_json(repo, "--staged")
    assert integrity(person) == [] and p1.returncode == 0                  # as before 0.9
    assert not any("integrity" in n or "record" in n for n in person["notes"])
    agent, p2 = run_json(repo, "--staged", env=as_agent(repo))             # the agent could have removed the marker itself
    assert integrity(agent) == [("gate.hook_missing", "(hook record)", "block")] and p2.returncode == 1


def test_a_hook_manager_without_a_record_is_a_note_not_a_failure(repo):
    (repo.path / ".husky").mkdir()
    repo.git("config", "core.hooksPath", ".husky")
    row, _ = doctor_row(repo)
    assert row["status"] == "ok" and "not checked" in row["detail"] and "husky" in row["detail"]


# ---------------------------------------------------------------------------------------------------- 7: signature and key

def test_a_bad_signature_is_a_note_and_the_digests_are_still_compared(repo):
    install_in(repo, "path")
    text = record_path(repo).read_text(encoding="utf-8")
    body, _, mac = text.rstrip("\n").rpartition("mac ")
    record_path(repo).write_text(body + "mac " + ("0" if mac[0] != "0" else "1") + mac[1:] + "\n", encoding="utf-8", newline="\n")
    data, proc = staged(repo)                                            # a person: a note, the digests still match
    assert integrity(data) == [] and proc.returncode == 0
    assert [n for n in data["notes"] if "signature" in n], data["notes"]
    data, proc = staged(repo, env=as_agent(repo))                        # an agent cannot compute the signature: a block
    assert integrity(data) == [("gate.hook_modified", "(hook record)", "block")] and proc.returncode == 1
    assert [n for n in data["notes"] if "signature" in n], data["notes"]
    append(hooks_dir(repo) / "pre-push", "\necho edited\n")
    data, proc = run_json(repo, "--staged")
    assert integrity(data) == [("gate.hook_modified", "(hook pre-push)", "fix")]
    assert [n for n in data["notes"] if "signature" in n]
    data, proc = run_json(repo, "--staged", env=as_agent(repo))
    assert sorted(integrity(data)) == [("gate.hook_modified", "(hook pre-push)", "block"),
                                       ("gate.hook_modified", "(hook record)", "block")]
    assert [n for n in data["notes"] if "signature" in n]
    assert doctor_row(repo)[0]["status"] in ("warn", "fail")


def test_an_agent_hook_run_and_doctor_never_create_the_key_or_its_folder(repo, tmp_path):
    install_in(repo, "path")
    shutil.rmtree(cache_dir(repo))                                       # no key, no cache folder
    for _ in range(2):                                                   # an agent cannot check the signature without the key: a block
        data, proc = staged(repo, env=as_agent(repo))
        assert integrity(data) == [("gate.hook_modified", "(hook record)", "block")] and proc.returncode == 1
        assert [n for n in data["notes"] if "key" in n or "signature" in n]
    data, proc = staged(repo)                                            # a person: a note
    assert integrity(data) == [] and proc.returncode == 0 and [n for n in data["notes"] if "key" in n or "signature" in n]
    assert doctor_row(repo, env=as_agent(repo))[0]["status"] in ("warn", "ok")
    assert doctor_row(repo)[0]["status"] in ("warn", "ok")
    assert not cache_dir(repo).exists(), "a read created the cache folder or the key"
    append(hooks_dir(repo) / "pre-push", "\necho edited\n")             # without a key the hooks are still compared
    data, _ = staged(repo, env=as_agent(repo))
    assert sorted(integrity(data)) == [("gate.hook_modified", "(hook pre-push)", "block"),
                                       ("gate.hook_modified", "(hook record)", "block")] and not cache_dir(repo).exists()


def test_a_deleted_record_is_a_block_for_an_agent_and_a_note_for_a_person(repo):
    install_in(repo, "path")
    record_path(repo).unlink()
    agent, proc = staged(repo, env=as_agent(repo))
    assert integrity(agent) == [("gate.hook_missing", "(hook record)", "block")] and proc.returncode == 1
    person, proc = run_json(repo, "--staged")
    assert integrity(person) == [] and proc.returncode == 0 and [n for n in person["notes"] if "record" in n]


# ---------------------------------------------------------------------------------------------------- 8: where the record lives

def test_a_linked_worktree_checks_the_record_and_hooks_of_the_common_directory(repo, tmp_path):
    install_in(repo, "path")
    wt = tmp_path / "linked"
    repo.git("worktree", "add", "-q", "-b", "side", str(wt))
    (wt / "a.py").write_text(CLEAN, encoding="utf-8", newline="\n")
    subprocess.run(["git", "add", "a.py"], cwd=wt, env={**repo.env}, check=True)
    data, proc = run_json(repo, "--staged", cwd=wt)
    assert integrity(data) == [] and not [n for n in data["notes"] if "record" in n], data["notes"]
    assert not (wt / ".git").is_dir() and record_path(repo).exists()
    (hooks_dir(repo) / "pre-push").unlink()
    data, proc = run_json(repo, "--staged", cwd=wt)
    assert integrity(data) == [("gate.hook_missing", "(hook pre-push)", "fix")] and proc.returncode == 1


def git_common(cwd, env=None):
    out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=cwd, env=env, capture_output=True,
                         text=True, check=True).stdout.strip()
    return os.path.normcase(os.path.realpath(out))


def test_common_dir_matches_git_in_every_layout(repo, tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_") and key not in ("GIT_CONFIG_NOSYSTEM",):
            monkeypatch.delenv(key, raising=False)
    sub = repo.path / "deep" / "er"
    sub.mkdir(parents=True)
    wt = tmp_path / "linked"
    repo.git("worktree", "add", "-q", "-b", "side", str(wt))
    (wt / "sub").mkdir()
    for cwd in (repo.path, sub, wt, wt / "sub"):
        got = aigate.Repo.discover(str(cwd)).common_dir
        assert os.path.normcase(os.path.realpath(got)) == git_common(cwd), cwd
    assert os.path.isabs(aigate.Repo.discover(str(wt)).common_dir)
    monkeypatch.setenv("GIT_DIR", str(repo.path / ".git"))                       # GIT_DIR (hooks of some tools run so)
    assert os.path.normcase(os.path.realpath(aigate.Repo.discover(str(repo.path)).common_dir)) == git_common(repo.path, os.environ)
    monkeypatch.setenv("GIT_DIR", str(repo.path / ".git" / "worktrees" / "linked"))
    monkeypatch.setenv("GIT_COMMON_DIR", str(repo.path / ".git"))                # GIT_COMMON_DIR itself
    monkeypatch.setenv("GIT_WORK_TREE", str(wt))
    assert os.path.normcase(os.path.realpath(aigate.Repo.discover(str(wt)).common_dir)) == \
        os.path.normcase(os.path.realpath(repo.path / ".git"))


# ---------------------------------------------------------------------------------------------------- 9: an agent never records or approves

def snapshot(repo):
    out = {}
    for base in (repo.path / ".git", repo.path / ".aigate", cache_dir(repo)):
        for root, _dirs, names in os.walk(base):
            for n in names:
                if n.endswith(".lock") or "objects" in root:
                    continue
                p = os.path.join(root, n)
                out[p] = open(p, "rb").read()
    return out


@pytest.mark.parametrize("who", ["CLAUDECODE", "config agent_env"])
def test_an_agent_cannot_run_setup_install_unvendor_trust_gate_or_trust(repo, who):
    if who == "CLAUDECODE":
        env = AGENT
    else:
        repo.write(".aigate/lite.toml", '[provenance]\nagent_env = ["MY_BOT"]\n')
        env = {"MY_BOT": "1"}
    for args in (("setup",), ("install",), ("install", "--vendor"), ("unvendor", "--force"), ("trust", "--gate"), ("trust",)):
        before = snapshot(repo)
        proc = repo.run(*args, env=env)
        assert proc.returncode == 1 and "AI agent" in proc.stderr and args[0] in proc.stderr, (args, proc.stderr)
        assert "person" in proc.stderr and "ask the human" in proc.stderr
        assert snapshot(repo) == before, args
    assert not hooks_dir(repo).joinpath("pre-commit").exists() and not record_path(repo).exists()
    assert not (repo.path / ".aigate" / "aigate_lite.py").exists() and not cache_dir(repo).exists()


def test_an_agent_cannot_unvendor_or_reinstall_over_a_person_install(repo):
    install_in(repo, "vendored")
    before = snapshot(repo)
    for args in (("unvendor", "--force"), ("setup",), ("install", "--vendor", "--force"), ("trust", "--gate")):
        assert repo.run(*args, env=AGENT).returncode == 1
    assert snapshot(repo) == before


def test_install_vendor_from_a_modified_copy_is_refused_for_an_agent(repo):
    install_in(repo, "vendored")
    copy = repo.path / ".aigate" / "aigate_lite.py"
    append(copy, "\n# a harmless edit\n")                                     # a modified copy: it keeps the refusal
    before = snapshot(repo)
    proc = subprocess.run([sys.executable, str(copy), "install", "--vendor", "--force"], cwd=repo.path,
                          env={**repo.env, **AGENT}, capture_output=True, text=True)
    assert proc.returncode == 1 and "AI agent" in proc.stderr
    assert snapshot(repo) == before


@needs_sh
def test_a_kept_newer_vendored_copy_is_not_approved(repo, tmp_path):
    install_in(repo, "vendored")
    copy = repo.path / ".aigate" / "aigate_lite.py"
    copy.write_bytes(copy.read_bytes().replace(f'__version__ = "{aigate.__version__}"'.encode(), b'__version__ = "99.0.0"', 1))
    sentinel = tmp_path / "sentinel"
    append(copy, sentinel_append(sentinel))
    proc = repo.run("setup", "--vendor", env=person_env(repo))
    assert proc.returncode == 0 and "NEWER" in proc.stdout + proc.stderr
    assert hashlib.sha256(copy.read_bytes()).hexdigest() not in gate_line(repo)
    commit = vendored_commit(repo, tmp_path)
    assert commit.returncode != 0 and not sentinel.exists() and "trust --gate" in commit.stdout + commit.stderr
    assert repo.run("trust", "--gate", env=person_env(repo)).returncode == 0
    assert vendored_commit(repo, tmp_path, "b.py").returncode == 0 and sentinel.exists()


# ---------------------------------------------------------------------------------------------------- 10: ci, baseline, config

def test_ci_range_and_all_ignore_the_local_record(repo):
    repo.write("b.py", CLEAN)
    repo.commit("second")
    install_in(repo, "path")
    append(hooks_dir(repo) / "pre-push", "\necho edited\n")
    (hooks_dir(repo) / "pre-commit").unlink()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD~1")
    assert integrity(ci_json(repo)) == []
    for args in (["--all"], ["--range", "HEAD~1..HEAD"]):
        data, _ = run_json(repo, *args)
        assert integrity(data) == [], args
    data, _ = run_json(repo, "--all", env=as_agent(repo))
    assert integrity(data) == []


def hook_fingerprint(repo):
    data, _ = staged(repo)
    return [f for f in data["findings"] if f["rule"] == "gate.hook_modified"][0]["fingerprint"]


def test_the_findings_are_never_baselined_overridden_or_allowed_for_an_agent(repo):
    assert "gate." in aigate.BASELINE_NEVER and {"gate.hook_missing", "gate.hook_modified"} <= aigate.FIXED_RULES
    for rule in ("gate.hook_missing", "gate.hook_modified"):
        r = aigate.RULES[rule]
        assert (r.action, r.severity, r.confidence, r.escalate) == ("block", "high", 1.0, False)
    install_in(repo, "path")
    append(hooks_dir(repo) / "pre-push", "\necho edited\n")
    fp = hook_fingerprint(repo)
    allow = '[[allow]]\nrule = "gate.hook_modified"\npath = "(hook pre-push)"\nreason = "mine"\n'
    repo.write(".aigate/baseline.json", json.dumps({"version": 1, "tool": "test", "entries": [
        {"rule": "gate.hook_modified", "path": "(hook pre-push)", "fingerprint": fp}]}))
    for overrides in ('[rules]\n"gate.hook_modified" = "off"\n', '[rules]\n"gate.*" = "warn"\n', "", allow):
        repo.write(".aigate/lite.toml", "version = 1\n" + overrides)
        repo.git("add", ".aigate")
        repo.git("commit", "-q", "--no-verify", "-m", "config")
        person, _ = staged(repo, env=person_env(repo))
        agent, _ = run_json(repo, "--staged", env=as_agent(repo))
        assert [a for _r, _p, a in integrity(agent)] == ["block"] and not [f for f in agent["findings"] if f["allowed"]], overrides
        if "allow" in overrides:
            assert [f["allowed"] for f in person["findings"] if f["rule"] == "gate.hook_modified"][0]     # a person may allow it
        else:
            assert [a for _r, _p, a in integrity(person)] == ["fix"] and person["verdict"] == "fix", overrides
        if "gate.*" in overrides:                                              # a wildcard is not a mistake: no new config_invalid
            assert not [f for f in person["findings"] if f["rule"] == "gate.config_invalid"]
    repo.write(".aigate/lite.toml", 'version = 1\n[rules]\n"gate.hook_modified" = "off"\n')
    stage_one(repo, "z.py")
    person, _ = run_json(repo, "--staged")
    assert [f for f in person["findings"] if f["rule"] == "gate.config_invalid"]              # its own name is


# ---------------------------------------------------------------------------------------------------- 11: skipping and isolation

@needs_sh
def test_an_unapproved_gate_with_aigate_skip_skips_for_a_person_and_stops_an_agent(repo, tmp_path):
    install_in(repo, "vendored")
    sentinel = tmp_path / "sentinel"
    tamper_vendored(repo, sentinel)
    done = vendored_commit(repo, tmp_path, AIGATE_SKIP="1")
    assert done.returncode == 0 and not sentinel.exists() and "skipped" in done.stdout + done.stderr
    stopped = vendored_commit(repo, tmp_path, "b.py", AIGATE_SKIP="1", CLAUDECODE="1")
    assert stopped.returncode != 0 and not sentinel.exists() and "trust --gate" in stopped.stdout + stopped.stderr


def test_the_manual_hmac_equals_the_standard_one_and_the_rfc_4231_vectors(monkeypatch):
    vectors = [(b"\x0b" * 20, b"Hi There", "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"),
               (b"Jefe", b"what do ya want for nothing?", "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"),
               (b"\xaa" * 20, b"\xdd" * 50, "773ea91e36800e46854db8ebd09181a72959098b3ef8c122d9635514ced565fe"),
               (bytes(range(1, 26)), b"\xcd" * 50, "82558a389a443c0ea4cc819899f2083a85f0faa3e578f8077a2e3ff46729665b"),
               (b"\xaa" * 131, b"Test Using Larger Than Block-Size Key - Hash Key First",
                "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54")]
    for key, data, want in vectors:
        assert aigate.fast_hmac(key, data) == want == hmac.new(key, data, "sha256").hexdigest()
        assert aigate._hmac(key, data) == want
    for size in (0, 1, 31, 32, 33, 64, 65, 200):
        assert aigate.fast_hmac(b"k" * 32, b"x" * size) == hmac.new(b"k" * 32, b"x" * size, "sha256").hexdigest()
    assert aigate.fast_sha256(b"abc") == hashlib.sha256(b"abc").hexdigest()
    monkeypatch.setitem(sys.modules, "_sha2", None)                        # neither builtin module: the hashlib fallback
    monkeypatch.setitem(sys.modules, "_sha256", None)
    assert aigate.fast_hmac(*vectors[1][:2]) == vectors[1][2] and aigate.fast_sha256(b"abc") == hashlib.sha256(b"abc").hexdigest()


@needs_sh
def test_an_agents_vendored_hook_runs_python_isolated_and_a_persons_does_not(repo, tmp_path):
    install_in(repo, "vendored")
    shim = tmp_path / "shim"
    shim.mkdir()
    marker = tmp_path / "ran"
    (shim / "sitecustomize.py").write_text(f"open({str(marker)!r}, 'w').write('x')\n", encoding="utf-8", newline="\n")
    done = vendored_commit(repo, tmp_path, "a.py", PYTHONPATH=str(shim), CLAUDECODE="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert not marker.exists(), "an agent's hook run must start Python with -I (PYTHONPATH ignored)"
    done = vendored_commit(repo, tmp_path, "b.py", PYTHONPATH=str(shim))
    assert done.returncode == 0 and marker.exists(), "a person's run keeps -P (the control that proves the shim works)"
    for kind in ("pre-commit", "pre-push", "commit-msg"):
        text = (hooks_dir(repo) / kind).read_text(encoding="utf-8")
        assert "PYOPT=-P" in text and "PYOPT=-I" in text and '$PYOPT -c "$LOADER"' in text


@posix_only          # the tr shim must be found first on PATH; the Windows runner's MSYS shell did not run it, so there the test proves nothing
@needs_sh
def test_a_persons_hook_spawns_no_tr_and_an_agents_declared_by_provenance_does(repo, tmp_path):
    install_in(repo, "vendored")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "tr.log"
    real = shutil.which("tr")
    (bin_dir / "tr").write_bytes(f'#!/bin/sh\necho spawned >> "{log.as_posix()}"\nexec "{real.replace(chr(92), "/")}" "$@"\n'.encode())
    (bin_dir / "tr").chmod(0o755)
    stage_one(repo)
    keep = [os.path.dirname(shutil.which("git")), os.path.dirname(SH)]

    def run(**extra):
        env = {**repo.env, **person_env(repo), **extra, "PATH": os.pathsep.join([str(bin_dir), *keep])}
        return subprocess.run([SH, str(hooks_dir(repo) / "pre-commit")], cwd=repo.path, env=env, text=True, capture_output=True)
    assert run(AIGATE_PYTHON=sys.executable).returncode == 0 and not log.exists()          # also not for the AIGATE_PYTHON test
    assert run(AIGATE_PROVENANCE="human").returncode == 0 and log.exists()                   # set at all: it is lower-cased by tr
    log.unlink()
    assert run(CLAUDECODE="1").returncode == 0 and not log.exists()                          # the plain variables need no tr


# ---------------------------------------------------------------------------------------------------- 12: housekeeping

def test_uninstall_deletes_the_record_and_a_person_may_reinstall(repo):
    install_in(repo, "path")
    assert repo.run("uninstall", env=person_env(repo)).returncode == 0
    assert not record_path(repo).exists()
    data, proc = run_json(repo, "--staged")
    assert integrity(data) == [] and proc.returncode == 0                                    # no hooks, no record: nothing to say


def test_the_record_is_a_small_signed_text_file_with_lf_endings(repo):
    install_in(repo, "vendored")
    raw = record_path(repo).read_bytes()
    assert len(raw) <= 8192 and b"\r" not in raw and raw.endswith(b"\n")
    lines = raw.decode("utf-8").splitlines()
    assert lines[0] == "aigate-lite installed v1" and lines[-1].startswith("mac ")
    assert any(ln.startswith("hook pre-commit ") for ln in lines) and any(ln.startswith("gate ") for ln in lines)
    assert any(ln == "mode vendored" for ln in lines) and any(ln == "hooks-dir hooks" for ln in lines)
    key = (cache_dir(repo) / "results.key").read_bytes()
    body = raw[:raw.rindex(b"mac ")]
    assert lines[-1] == "mac " + hmac.new(key, b"aigate-lite installed v1\0" + body, "sha256").hexdigest()
    if os.name != "nt":
        assert stat.S_IMODE(record_path(repo).stat().st_mode) == 0o600
    assert b"json" not in raw


@needs_sh
def test_the_vendored_and_path_hooks_are_valid_sh(tmp_path):
    for vendored in (True, False):
        for kind in ("pre-commit", "pre-push", "commit-msg"):
            text = aigate.hook_script(kind, vendored, sys.executable, str(SCRIPT), approved=["c" * 64 + ":0.9.0"])
            hook = tmp_path / f"{kind}-{vendored}"
            hook.write_text(text, encoding="utf-8", newline="\n")
            proc = subprocess.run([SH, "-n", str(hook)], capture_output=True, text=True)
            assert proc.returncode == 0, proc.stderr
