"""`aigate-lite agent-hook claude-code` as a process, with real repositories: the exit protocol, the plain `git commit` checked
on the index, the commits it cannot see the index of, the fast path, hostile input, and the same answer for everyone."""
import json
import os
import subprocess
import sys

import pytest

from agent_hook_helpers import AGENT_VARS, SPEC, hook_in_repo, payload, person_env, raw_of, run_hook, shell
from cache_helpers import clean_env
from conftest import SCRIPT, aigate

BREAKPOINT = "def f():\n    " + "break" + "point()\n"
CLEAN = "def add(a, b):\n    return a + b\n"
HEAVY = ("ast", "dataclasses", "subprocess", "json", "tomllib", "argparse", "hashlib", "urllib", "concurrent", "shlex", "base64")


def stage(repo, files):
    for rel, text in files.items():
        repo.write(rel, text)
    repo.add()


def install_hook(repo):
    proc = repo.run("install", env=person_env(repo))
    assert proc.returncode == 0, proc.stdout + proc.stderr


# ------------------------------------------------------------------------------------------------ the exit protocol


def test_a_refusal_is_exit_2_with_the_reason_on_stderr_and_nothing_on_stdout(tmp_path):
    proc = run_hook(shell(tmp_path, "git commit -m x --no-verify"), tmp_path)
    assert proc.returncode == 2 and proc.out == ""
    assert proc.err.startswith("aigate-lite agent-hook: refused (bypass-flag):") and "  fix: " in proc.err
    assert "Traceback" not in proc.err


def test_a_harmless_command_is_exit_0_and_silent(tmp_path):
    proc = run_hook(shell(tmp_path, "ls -la"), tmp_path)
    assert (proc.returncode, proc.out, proc.err) == (0, "", "")


def test_the_recorded_payloads_have_the_documented_fields(tmp_path):
    common, events = SPEC["common"], SPEC["events"]
    assert {"session_id", "transcript_path", "cwd", "permission_mode", "hook_event_name"} <= set(common)
    assert common["hook_event_name"] == "PreToolUse" and ".claude" in common["transcript_path"]
    assert events["bash_ls"]["tool_input"]["command"] == "ls -la"
    assert SPEC["_source"]["url"] == "https://code.claude.com/docs/en/hooks" and SPEC["_source"]["verified"] == "2026-12-15"
    for name, event in events.items():
        body = {**common, "cwd": str(tmp_path), **json.loads(json.dumps(event).replace("<CWD>", str(tmp_path).replace("\\", "\\\\")))}
        proc = run_hook(body, tmp_path)
        assert proc.returncode == (2 if name in ("bash_commit_no_verify", "edit_hook") else 0), (name, proc.err)
        assert proc.out == ""


def test_the_hook_is_not_in_the_help_and_not_an_option_of_check():
    helptext = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True).stdout
    assert "agent-hook" not in helptext and "agent-setup" in helptext
    proc = subprocess.run([sys.executable, str(SCRIPT), "agent-hook", "other-agent"], input=b"{}", capture_output=True)
    assert proc.returncode == 2 and proc.stdout == b""


# ------------------------------------------------------------------------------------------------ hostile input


def test_hostile_stdin_never_gives_exit_1_a_traceback_or_stdout(tmp_path):
    deep = b'{"tool_name":"Bash","tool_input":{"command":"git commit -n"},"x":' + b"[" * 100000 + b"]" * 100000 + b"}"
    deep_quiet = b'{"tool_name":"Bash","tool_input":{"command":"ls"},"x":' + b"[" * 100000 + b"]" * 100000 + b"}"
    cases = [(b"", 0), (b"\n", 0), (b"not json", 0), (b"not json git commit -n", 2), (b"[]", 0), (b"null", 0), (b"{}", 0),
             (b'{"tool_name":"Bash"}', 0), (b'{"tool_name":"Bash","tool_input":{"command":5}}', 0),
             (b'{"tool_name":"Bash","tool_input":{"command":"git commit -n"', 2),
             (b"\xff\xfe\x00git commit", 2), (b"\xff\xfe\x00ls", 0),
             (b'{"tool_name":"Bash","tool_input":{"command":"git commit -n \xff"}}', 2), (deep, 2), (deep_quiet, 0),
             (b'{"tool_name":"Write","tool_input":{}}', 0), (b'{"tool_name":"Write","tool_input":{"file_path":5}}', 0),
             (b'{"tool_name":"Write","tool_input":{"file_path":".git/hooks/x"}}', 2),
             (('{"tool_name":"Bash","tool_input":{"command":"git commit -n"},"cwd":"' + "a" * 100000 + '"}').encode(), 2)]
    for raw, expected in cases:
        proc = run_hook(raw, tmp_path)
        assert proc.returncode == expected, (raw[:60], proc.returncode, proc.err[-300:])
        assert proc.out == "" and "Traceback" not in proc.err, raw[:60]


def test_stdin_that_is_not_json_is_exit_2_for_commit_like_text_and_0_otherwise(tmp_path):
    assert run_hook(b"git commit -n", tmp_path).returncode == 2
    assert run_hook(b"git push", tmp_path).returncode == 2
    assert run_hook(b"ls -la", tmp_path).returncode == 0
    proc = run_hook(b'{"tool_name": "Bash", "tool_input": {"command": "git commit -n"', tmp_path)
    assert proc.returncode == 2 and "refused (bad-payload)" in proc.err


def test_a_payload_over_the_size_limit_is_refused_and_one_under_it_is_read(tmp_path):
    big = run_hook(b"x" * (16 * 1024 * 1024 + 1), tmp_path)
    assert big.returncode == 2 and "refused (too-large)" in big.err and big.out == ""
    body = shell(tmp_path, "ls")
    body["tool_input"]["description"] = "d" * (2 * 1024 * 1024)
    ok = run_hook(body, tmp_path)
    assert (ok.returncode, ok.out, ok.err) == (0, "", "")


def test_a_non_utf8_command_is_judged_by_its_bytes(tmp_path):
    assert run_hook(b'{"tool_name":"Bash","tool_input":{"command":"ls \xff"}}', tmp_path).returncode == 0
    assert run_hook(b'{"tool_name":"Bash","tool_input":{"command":"git commit -n \xff"}}', tmp_path).returncode == 2


def test_unicode_escapes_and_ansi_c_quoting_are_decoded_before_the_check(tmp_path):
    raw = b'{"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":"%s","tool_input":{"command":"\\u0067it commit -n"}}' % \
        str(tmp_path).replace("\\", "\\\\").encode()
    proc = run_hook(raw, tmp_path)
    assert proc.returncode == 2 and "refused (bypass-flag)" in proc.err


def test_the_payload_text_is_never_executed(tmp_path):
    for cmd, code in (('git commit -m "$(touch pwned_1)"', 2), ("git commit -m `touch pwned_2`", 2), ("git status; $(touch pwned_3)", 0)):
        assert run_hook(shell(tmp_path, cmd), tmp_path).returncode == code, cmd
    assert list(tmp_path.iterdir()) == []


# ------------------------------------------------------------------------------------------------ the fast path


@pytest.mark.parametrize("make", [lambda p: shell(p, "ls -la"), lambda p: shell(p, "Get-ChildItem", "PowerShell"),
                                  lambda p: payload("Write", p, file_path=str(p / "src" / "x.py"), content="print('hi')\n"),
                                  lambda p: payload("Read", p, file_path=str(p / "src" / "x.py"))],
                         ids=["bash", "powershell", "write", "read"])
def test_a_harmless_call_imports_nothing_heavy_and_prints_nothing(tmp_path, make):
    body = raw_of(make(tmp_path))
    proc, names = _importtime(body, tmp_path)
    assert proc.returncode == 0 and proc.stdout == b""
    assert [n for n in names if n.split(".")[0] in HEAVY] == []
    assert [ln for ln in proc.stderr.decode("utf-8", "replace").splitlines() if not ln.startswith("import time:")] == []


def test_a_refused_write_is_decided_without_the_parser_too(tmp_path):
    (tmp_path / ".git").mkdir()
    body = raw_of(payload("Write", tmp_path, file_path=str(tmp_path / ".git" / "hooks" / "pre-commit"), content="x"))
    proc, names = _importtime(body, tmp_path)
    assert proc.returncode == 2 and b"refused (protected-path)" in proc.stderr
    assert [n for n in names if n.split(".")[0] in HEAVY] == []


def _importtime(body, cwd):
    env = {k: v for k, v in os.environ.items() if k not in AGENT_VARS and not k.startswith("AIGATE_")}
    proc = subprocess.run([sys.executable, "-X", "importtime", str(SCRIPT), "agent-hook", "claude-code"], cwd=str(cwd), env=env,
                          input=body, capture_output=True)
    names = {ln.split("|")[-1].strip() for ln in proc.stderr.decode("utf-8", "replace").splitlines()
             if ln.startswith("import time:") and "|" in ln}
    assert names
    return proc, names


def test_the_installed_module_form_also_takes_the_early_path(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in AGENT_VARS and not k.startswith("AIGATE_")}
    env["PYTHONPATH"] = str(SCRIPT.parent)
    proc = subprocess.run([sys.executable, "-m", "aigate_lite", "agent-hook", "claude-code"], cwd=str(tmp_path), env=env,
                          input=raw_of(shell(tmp_path, "git commit -n")), capture_output=True)
    assert proc.returncode == 2 and b"refused (bypass-flag)" in proc.stderr and proc.stdout == b""


# ------------------------------------------------------------------------------------------------ a plain git commit is checked


def test_a_plain_commit_with_a_debugger_line_is_stopped_with_the_agent_report(repo):
    stage(repo, {"a.py": BREAKPOINT})
    proc = hook_in_repo(repo, "git commit -m x")
    assert proc.returncode == 2 and proc.out == ""
    lines = proc.err.splitlines()
    assert lines[0] == "aigate-lite agent-hook: this commit would be stopped (verdict fix); fix these, then run the same git commit again"
    assert lines[1].startswith("AIGATE protocol=1 verdict=fix risk=") and lines[-1] == "END" and lines[-2].startswith("TOOL aigate-lite ")
    assert any(ln.startswith("FIX code.debug_leftover a.py:") for ln in lines) and proc.err.isascii()


def test_a_plain_commit_of_a_clean_change_passes_silently(repo):
    stage(repo, {"a.py": CLEAN})
    proc = hook_in_repo(repo, "git commit -m x")
    assert (proc.returncode, proc.out, proc.err) == (0, "", "")


def test_a_plain_commit_with_nothing_staged_passes(repo):
    proc = hook_in_repo(repo, "git commit -m x")
    assert (proc.returncode, proc.out, proc.err) == (0, "", "")


def test_the_usual_heredoc_message_still_counts_as_a_plain_commit(repo):
    msg = "git commit -m \"$(cat <<'EOF'\nfix: don't break the build\n\nA body with 'quotes' and a $(not run) line.\nEOF\n)\""
    stage(repo, {"a.py": BREAKPOINT})
    stopped = hook_in_repo(repo, msg)
    assert stopped.returncode == 2 and "FIX code.debug_leftover" in stopped.err
    stage(repo, {"a.py": CLEAN})
    assert hook_in_repo(repo, msg).returncode == 0


def test_a_commit_in_another_folder_is_checked_there(repo):
    stage(repo, {"a.py": BREAKPOINT})
    proc = run_hook(shell(repo.path.parent, f'git -C "{repo.path}" commit -m x'), repo.path.parent,
                    env={**clean_env(repo), "AIGATE_PROVENANCE": "human"})
    assert proc.returncode == 2 and "FIX code.debug_leftover" in proc.err


def test_a_commit_where_there_is_no_repository_is_left_to_git(tmp_path):
    proc = run_hook(shell(tmp_path, "git commit -m x"), tmp_path)
    assert (proc.returncode, proc.out, proc.err) == (0, "", "")


def test_a_commit_needs_a_working_directory(tmp_path):
    body = shell(tmp_path, "git commit -m x")
    body["cwd"] = "relative"
    proc = run_hook(body, tmp_path)
    assert proc.returncode == 2 and "refused (bad-payload)" in proc.err


def test_the_hook_checks_as_an_agent_whatever_the_environment_says(repo):
    """Staging a workflow file is a BLOCK only for an AI agent; the hook must report it with every environment."""
    stage(repo, {".github/workflows/ci.yml": "name: x\non: push\njobs: {}\n"})
    seen = {who: hook_in_repo(repo, "git commit -m x", who=who) for who in ("person", "agent", "bare")}
    assert {p.returncode for p in seen.values()} == {2}
    assert "scope.forbidden_path" in seen["person"].err
    assert len({p.err for p in seen.values()}) == 1


@pytest.mark.parametrize("command,files,code", [
    ("git commit -m x --no-verify", {}, 2), ("git status", {}, 0), ("git commit -m x", {"a.py": BREAKPOINT}, 2),
    ("git commit -m x", {"a.py": CLEAN}, 0), ("rm .git/hooks/pre-commit", {}, 2),
    ("git add a.py && git commit -m x", {"a.py": BREAKPOINT}, 2), ("unset CLAUDECODE", {}, 2)],
    ids=lambda v: v if isinstance(v, str) else "")
def test_a_person_and_an_agent_get_byte_identical_answers(repo, command, files, code):
    if files:
        stage(repo, files)
    answers = []
    for who in ("person", "agent", "bare"):
        proc = hook_in_repo(repo, command, who=who)
        answers.append((proc.returncode, proc.out, proc.err))
    assert answers[0] == answers[1] == answers[2] and answers[0][0] == code and answers[0][1] == ""
    assert (answers[0][2] == "") == (code == 0) and (code == 0 or answers[0][2].startswith("aigate-lite agent-hook:"))


# ------------------------------------------------------------------------------------------------ commits whose index is not known yet

NOT_PLAIN = ["git add a.py && git commit -m x", "git commit -am x", "git commit -m x a.py", "git commit --amend -m x",
             "git commit -a -m x", "git commit -m x -i a.py", "git commit -p", "cd . && git commit -m x",
             "git commit -m x && git push", "git commit -m x; git status", "(git commit -m x)", "sh -c 'git commit -m x'",
             "git commit -m x --only a.py", "git commit --all -m x", "git commit --pathspec-from-file=list.txt -m x",
             "GIT_INDEX_FILE=/tmp/i git commit -m x", "git commit -m x -- a.py", "git -C . commit -m x && echo done"]


@pytest.mark.parametrize("command", NOT_PLAIN)
def test_a_commit_that_picks_files_is_left_to_the_git_hook_when_there_is_one(repo, command):
    stage(repo, {"a.py": BREAKPOINT})
    install_hook(repo)
    proc = hook_in_repo(repo, command)
    assert (proc.returncode, proc.out, proc.err) == (0, "", ""), proc.err


@pytest.mark.parametrize("command", NOT_PLAIN)
def test_a_commit_that_picks_files_is_refused_when_nothing_else_will_check_it(repo, command):
    stage(repo, {"a.py": BREAKPOINT})
    proc = hook_in_repo(repo, command)
    assert proc.returncode == 2 and proc.out == ""
    assert proc.err.startswith("aigate-lite agent-hook: refused (split-commit): this commit stages or picks files in the same call, "
                               "so the gate cannot see what will be committed\n  command: ")
    assert "  fix: run git add (or cd) as its own step, then a plain git commit -m ... alone" in proc.err


def test_the_stale_index_is_never_used_for_a_commit_that_is_not_plain(repo):
    """The index holds a debugger line now, but `git add b.py` first would not have changed it: either way the answer must come
    from the hook, never from a report on the stale index."""
    stage(repo, {"a.py": BREAKPOINT})
    install_hook(repo)
    proc = hook_in_repo(repo, "git add b.py && git commit -m x")
    assert proc.returncode == 0 and "AIGATE" not in proc.err and "debug_leftover" not in proc.err


def test_the_hook_manager_config_that_names_the_gate_counts_as_an_active_hook(repo):
    repo.write(".pre-commit-config.yaml", "repos:\n  - repo: local\n    hooks:\n      - id: aigate-lite\n        name: aigate-lite\n"
                                          "        entry: aigate-lite check --staged\n        language: system\n")
    repo.write(".git/hooks/pre-commit", "#!/bin/sh\nexec pre-commit run\n")      # the hook git runs for the manager
    stage(repo, {"a.py": BREAKPOINT})
    assert hook_in_repo(repo, "git add a.py && git commit -m x").returncode == 0
    assert aigate.aigate_commit_hook_active(str(repo.path)) is True


def test_a_hook_that_is_not_ours_is_not_an_active_hook(repo):
    repo.write(".git/hooks/pre-commit", "#!/bin/sh\nexit 0\n")
    assert aigate.aigate_commit_hook_active(str(repo.path)) is False


def test_an_aliased_commit_is_seen_one_level_deep(repo):
    repo.git("config", "alias.ci", "commit")
    repo.git("config", "alias.zap", "!git commit -n")
    repo.git("config", "alias.loud", "commit --no-verify")
    assert hook_in_repo(repo, "git ci -n -m x").returncode == 2
    assert "refused (bypass-flag)" in hook_in_repo(repo, "git zap").err
    assert "refused (bypass-flag)" in hook_in_repo(repo, "git loud -m x").err
    stage(repo, {"a.py": BREAKPOINT})
    stopped = hook_in_repo(repo, "git ci -m x")
    assert stopped.returncode == 2 and "FIX code.debug_leftover" in stopped.err
    stage(repo, {"a.py": CLEAN})
    assert hook_in_repo(repo, "git ci -m x").returncode == 0
    assert hook_in_repo(repo, "git status").returncode == 0


def test_a_known_git_command_never_starts_a_git_process_to_look_for_an_alias(repo, monkeypatch):
    calls = []
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a) or real(*a, **k))
    assert aigate.agent_hook_run(raw_of(shell(repo.path, "git status && git log -n 3")))[0] == 0
    assert calls == []


# ------------------------------------------------------------------------------------------------ the bench rows


def test_the_bench_measures_the_agent_hook_rows_and_reports_them_without_a_gate(tmp_path):
    from test_bench_budget import bench
    assert bench.AGENT_HOOK_ROWS == ("agent-hook-noop", "agent-hook-noop-vendored", "agent-hook-write", "agent-hook-commit")
    rows = bench.measure_agent_hook(sys.executable, str(SCRIPT), 2)
    assert set(rows) == set(bench.AGENT_HOOK_ROWS)
    assert all(r["median_ms"] > 0 and r["runs"] == 2 for r in rows.values())
    assert not set(bench.AGENT_HOOK_ROWS) & set(bench.AGAINST_MEASURES) and bench.AGENT_HOOK_TARGET_MS == 60
    assert bench.against_gates({name: {"old": r, "new": {**r, "median_ms": r["median_ms"] * 10, "p95_ms": r["p95_ms"] * 10}}
                                for name, r in rows.items()}) == []
    assert "agent-hook-noop" in bench.table({"agent-hook-noop": rows["agent-hook-noop"]})
