"""`aigate-lite agent-setup claude-code`: the settings entry it writes, merging, idempotence, --remove, the refusal for an AI
agent, the notes, and the doctor row. Every test uses a temporary repository and a temporary home folder: nothing real is touched."""
import json
import os
import subprocess
import sys

import pytest

from agent_hook_helpers import AGENT_VARS, person_env
from conftest import SCRIPT, aigate

MATCHER = "Bash|PowerShell|Write|Edit"
FILE = ".claude/settings.local.json"
TRUST = "note: Claude Code runs project hooks only after its workspace-trust dialog is accepted (with -p or the SDK the folder counts as trusted)"


def entry(command=None, script=None):
    return {"matcher": MATCHER, "hooks": [{"type": "command", "command": command or sys.executable,
                                           "args": ["-I", script or str(SCRIPT), "agent-hook", "claude-code"],
                                           "timeout": 120, "onFailure": "block"}]}


def env_for(repo, tmp_path, **extra):
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return person_env(repo, HOME=str(home), USERPROFILE=str(home), **extra)


def setup(repo, tmp_path, *args, **extra):
    return repo.run("agent-setup", *args, env=env_for(repo, tmp_path, **extra))


def settings(repo):
    return json.loads((repo.path / FILE).read_text(encoding="utf-8"))


def put(repo, data, name=FILE):
    text = data if isinstance(data, str) else json.dumps(data, indent=2) + "\n"
    repo.write(name, text)
    return (repo.path / name).read_bytes()


def test_setup_writes_the_exec_form_entry_with_the_absolute_interpreter(repo, tmp_path):
    proc = setup(repo, tmp_path, "claude-code")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert settings(repo) == {"hooks": {"PreToolUse": [entry()]}}
    raw = (repo.path / FILE).read_bytes()
    assert raw == (json.dumps(settings(repo), indent=2, ensure_ascii=False) + "\n").encode("utf-8") and b"\r" not in raw
    assert os.path.isabs(settings(repo)["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
    first = proc.stdout.splitlines()[0]
    assert first.startswith("set up claude-code: wrote .claude/settings.local.json") and "agent-hook claude-code" in first


def test_setup_does_not_write_the_committed_settings_file(repo, tmp_path):
    assert setup(repo, tmp_path, "claude-code").returncode == 0
    assert not (repo.path / ".claude" / "settings.json").exists()
    assert not [p for p in (repo.path / ".claude").iterdir() if p.name != "settings.local.json"]


def test_the_written_entry_really_blocks_and_really_passes(repo, tmp_path):
    assert setup(repo, tmp_path, "claude-code").returncode == 0
    handler = settings(repo)["hooks"]["PreToolUse"][0]["hooks"][0]
    command = [handler["command"], *handler["args"]]
    for text, code in (("ls -la", 0), ("git commit -m x --no-verify", 2)):
        body = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(repo.path), "tool_input": {"command": text}}
        proc = subprocess.run(command, input=json.dumps(body).encode(), cwd=repo.path, capture_output=True,
                              env={k: v for k, v in os.environ.items() if k not in AGENT_VARS})
        assert proc.returncode == code and proc.stdout == b"", proc.stderr


def test_setup_twice_is_the_same_bytes_and_says_so(repo, tmp_path):
    setup(repo, tmp_path, "claude-code")
    path = repo.path / FILE
    before, stamp = path.read_bytes(), path.stat().st_mtime_ns
    proc = setup(repo, tmp_path, "claude-code")
    assert proc.returncode == 0 and proc.stdout.splitlines()[0].startswith("already set up")
    assert path.read_bytes() == before and path.stat().st_mtime_ns == stamp


def test_setup_merges_into_an_existing_file_and_remove_restores_it(repo, tmp_path):
    other = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo hi"}]}
    original = {"permissions": {"allow": ["Bash(ls:*)"]}, "env": {"A": "1"},
                "hooks": {"PreToolUse": [other], "PostToolUse": [{"matcher": "Write", "hooks": [{"type": "command", "command": "fmt"}]}]}}
    put(repo, original)
    assert setup(repo, tmp_path, "claude-code").returncode == 0
    merged = settings(repo)
    assert merged["permissions"] == original["permissions"] and merged["env"] == original["env"]
    assert merged["hooks"]["PostToolUse"] == original["hooks"]["PostToolUse"]
    assert merged["hooks"]["PreToolUse"] == [other, entry()]
    again = (repo.path / FILE).read_bytes()
    assert setup(repo, tmp_path, "claude-code").returncode == 0 and (repo.path / FILE).read_bytes() == again
    proc = setup(repo, tmp_path, "--remove", "claude-code")
    assert proc.returncode == 0 and "removed" in proc.stdout.splitlines()[0]
    assert settings(repo) == original


def test_remove_deletes_the_empty_parents_and_then_the_file(repo, tmp_path):
    setup(repo, tmp_path, "claude-code")
    assert setup(repo, tmp_path, "--remove", "claude-code").returncode == 0
    assert not (repo.path / FILE).exists()
    put(repo, {"model": "x"})
    setup(repo, tmp_path, "claude-code")
    setup(repo, tmp_path, "--remove", "claude-code")
    assert settings(repo) == {"model": "x"}


def test_remove_without_a_handler_changes_nothing(repo, tmp_path):
    before = put(repo, {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo hi"}]}]}})
    proc = setup(repo, tmp_path, "--remove", "claude-code")
    assert proc.returncode == 0 and "not set up" in proc.stdout and (repo.path / FILE).read_bytes() == before


def test_a_handler_of_ours_that_differs_is_replaced_in_place(repo, tmp_path):
    stale = entry(command=str(tmp_path / "old" / "python.exe"), script=str(tmp_path / "old" / "aigate_lite.py"))
    other = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo hi"}]}
    put(repo, {"hooks": {"PreToolUse": [other, stale]}})
    proc = setup(repo, tmp_path, "claude-code")
    assert proc.returncode == 0 and proc.stdout.splitlines()[0].startswith("set up claude-code: updated")
    assert settings(repo)["hooks"]["PreToolUse"] == [other, entry()]


@pytest.mark.parametrize("text", ["not json", "[]", '{"hooks": []}', '{"hooks": {"PreToolUse": {}}}', "", '{"hooks": null}',
                                  "{\"a\": 1,}"])
def test_a_settings_file_that_cannot_be_merged_is_refused_and_left_alone(repo, tmp_path, text):
    before = put(repo, text)
    proc = setup(repo, tmp_path, "claude-code")
    assert proc.returncode == 1 and (repo.path / FILE).read_bytes() == before
    assert "aigate-lite:" in proc.stderr and "fix:" in proc.stderr
    removal = setup(repo, tmp_path, "--remove", "claude-code")
    assert removal.returncode == 1 and (repo.path / FILE).read_bytes() == before


def test_no_temporary_file_is_left_behind(repo, tmp_path):
    setup(repo, tmp_path, "claude-code")
    assert sorted(p.name for p in (repo.path / ".claude").iterdir()) == ["settings.local.json"]
    setup(repo, tmp_path, "--remove", "claude-code")
    assert not (repo.path / ".claude").exists() or list((repo.path / ".claude").iterdir()) == []


def test_the_self_test_must_pass_before_anything_is_written(repo, tmp_path, monkeypatch):
    monkeypatch.chdir(repo.path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for name in AGENT_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(aigate, "agent_hook_selftest", lambda command, cwd: "exit 1 for `ls` (expected 0): No module named aigate_lite")
    args = aigate.build_parser().parse_args(["agent-setup", "claude-code"])
    code = aigate.cmd_agent_setup(args)
    assert code == 1 and not (repo.path / ".claude").exists()


def test_the_self_test_runs_the_exact_command_for_a_pass_and_a_refusal(repo):
    command = [sys.executable, "-I", str(SCRIPT), "agent-hook", "claude-code"]
    assert aigate.agent_hook_selftest(command, str(repo.path)) is None
    problem = aigate.agent_hook_selftest([sys.executable, "-I", "-c", "import sys; sys.exit(1)"], str(repo.path))
    assert problem and "expected 0" in problem
    problem = aigate.agent_hook_selftest([sys.executable, "-I", "-c", "import sys; sys.stdin.read()"], str(repo.path))
    assert problem and "expected 2" in problem


def test_setup_outside_a_repository_writes_nothing(tmp_path):
    folder = tmp_path / "plain"
    folder.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in AGENT_VARS and not k.startswith("AIGATE_")}
    proc = subprocess.run([sys.executable, str(SCRIPT), "agent-setup", "claude-code"], cwd=folder, env={**env, "GIT_CEILING_DIRECTORIES": str(tmp_path)},
                          capture_output=True, text=True)
    assert proc.returncode == 2 and not (folder / ".claude").exists() and "not inside a git repository" in proc.stderr


def test_an_unknown_agent_is_refused_with_the_supported_list(repo, tmp_path):
    proc = setup(repo, tmp_path, "gemini-cli")
    assert proc.returncode == 2 and "claude-code" in proc.stderr and not (repo.path / ".claude").exists()
    assert setup(repo, tmp_path).returncode == 2


# ------------------------------------------------------------------------------------------------ an AI agent


def test_setup_and_remove_refuse_for_an_ai_agent_and_touch_nothing(repo, tmp_path):
    proc = setup(repo, tmp_path, "claude-code", CLAUDECODE="1")
    assert proc.returncode == 1 and "refuses to run for an AI agent" in proc.stderr and not (repo.path / ".claude").exists()
    setup(repo, tmp_path, "claude-code")
    before = (repo.path / FILE).read_bytes()
    proc = setup(repo, tmp_path, "--remove", "claude-code", CLAUDECODE="1")
    assert proc.returncode == 1 and (repo.path / FILE).read_bytes() == before
    for var in ("AI_AGENT", "GEMINI_CLI", "AIGATE_AGENT", "CODEX_THREAD_ID", "CURSOR_AGENT", "OPENCODE", "CLINE_ACTIVE"):
        assert setup(repo, tmp_path, "--remove", "claude-code", **{var: "1"}).returncode == 1
    assert setup(repo, tmp_path, "--remove", "claude-code", AIGATE_PROVENANCE="agent").returncode == 1
    assert (repo.path / FILE).read_bytes() == before


def test_list_prints_for_everyone_and_claims_nothing_about_other_agents(repo, tmp_path):
    expected = ["claude-code  supported: PreToolUse hook, https://code.claude.com/docs/en/hooks, verified 2026-12-15",
                "other agents: not verified (no adapter ships)"]
    for extra in ({}, {"CLAUDECODE": "1"}):
        proc = setup(repo, tmp_path, "--list", **extra)
        assert proc.returncode == 0 and proc.stdout.splitlines() == expected, proc.stdout + proc.stderr
        assert not (repo.path / ".claude").exists()


# ------------------------------------------------------------------------------------------------ the notes


def test_the_trust_note_is_always_printed(repo, tmp_path):
    assert TRUST in setup(repo, tmp_path, "claude-code").stdout.splitlines()


def test_a_local_settings_file_that_git_would_commit_gets_a_note(repo, tmp_path):
    note = "note: .claude/settings.local.json is not git-ignored; add it to .gitignore (it holds a path on this machine)"
    assert note in setup(repo, tmp_path, "claude-code").stdout.splitlines()
    assert not (repo.path / ".gitignore").exists()
    repo.write(".gitignore", ".claude/settings.local.json\n")
    assert note not in setup(repo, tmp_path, "claude-code").stdout


def test_no_aigate_pre_commit_hook_is_a_note_and_an_installed_one_is_not(repo, tmp_path):
    note = "note: no aigate pre-commit hook is active in this repository; run: aigate-lite setup"
    assert note in setup(repo, tmp_path, "claude-code").stdout.splitlines()
    assert repo.run("install", env=env_for(repo, tmp_path)).returncode == 0
    out = setup(repo, tmp_path, "claude-code").stdout
    assert note not in out and "first layer" not in out


@pytest.mark.parametrize("where,name", [("repo", ".claude/settings.json"), ("repo", ".claude/settings.local.json"),
                                         ("home", ".claude/settings.json")])
def test_disable_all_hooks_in_any_of_three_files_is_a_note(repo, tmp_path, where, name):
    base = repo.path if where == "repo" else tmp_path / "home"
    (base / name).parent.mkdir(parents=True, exist_ok=True)
    (base / name).write_text('{"disableAllHooks": true}\n', encoding="utf-8", newline="\n")
    out = setup(repo, tmp_path, "claude-code").stdout
    assert any(ln.startswith("note: disableAllHooks is true in ") and name in ln.replace("\\", "/") for ln in out.splitlines()), out


def test_no_disable_all_hooks_note_when_it_is_false_or_absent(repo, tmp_path):
    repo.write(".claude/settings.json", '{"disableAllHooks": false}\n')
    proc = setup(repo, tmp_path, "claude-code")
    assert proc.returncode == 0 and (repo.path / FILE).exists() and "disableAllHooks" not in proc.stdout


def test_setup_is_announced_when_the_repository_is_not_the_current_folder(repo, tmp_path):
    sub = repo.path / "sub"
    sub.mkdir()
    proc = subprocess.run([sys.executable, str(SCRIPT), "agent-setup", "claude-code"], cwd=sub, env=env_for(repo, tmp_path),
                          capture_output=True, text=True)
    assert proc.returncode == 0 and "using the git repository at" in proc.stderr
    assert (repo.path / FILE).exists() and not (sub / ".claude").exists()


# ------------------------------------------------------------------------------------------------ the gate's own view of the files


def test_an_agent_that_commits_the_agent_settings_gets_a_forbidden_path_block(repo):
    for name in (".claude/settings.json", ".claude/settings.local.json"):
        repo.write(name, '{"hooks": {}}\n')
        repo.add()
        agent = repo.check("--staged", "--offline", env={"CLAUDECODE": "1"})
        hits = [f for f in agent["findings"] if f["rule"] == "scope.forbidden_path"]
        assert agent["verdict"] == "block" and hits and hits[0]["path"] == name and hits[0]["action"] == "block"
        repo.git("reset", "-q")
        (repo.path / name).unlink()


def test_a_person_who_commits_the_agent_settings_gets_a_config_changed_warning(repo):
    for name in (".claude/settings.json", ".claude/settings.local.json"):
        repo.write(name, '{"hooks": {}}\n')
        repo.add()
        person = repo.check("--staged", "--offline")
        hits = [f for f in person["findings"] if f["rule"] == "gate.config_changed"]
        assert hits and hits[0]["path"] == name and hits[0]["action"] == "warn" and person["verdict"] != "block"
        assert not [f for f in person["findings"] if f["rule"] == "scope.forbidden_path"]
        repo.git("reset", "-q")
        (repo.path / name).unlink()


def test_the_documented_defaults_say_the_same(repo):
    cfg = aigate.DEFAULT_CONFIG["paths"]["forbidden_for_agents"]
    assert ".claude/settings.json" in cfg and ".claude/settings.local.json" in cfg


# ------------------------------------------------------------------------------------------------ uninstall and doctor


def test_uninstall_reminds_the_person_while_the_agent_hook_is_still_set(repo, tmp_path):
    repo.run("install", env=env_for(repo, tmp_path))
    quiet = repo.run("uninstall", env=env_for(repo, tmp_path))
    assert "agent hook" not in quiet.stdout + quiet.stderr
    setup(repo, tmp_path, "claude-code")
    repo.run("install", env=env_for(repo, tmp_path))
    proc = repo.run("uninstall", env=env_for(repo, tmp_path))
    assert proc.returncode == 0 and "agent hook still set: aigate-lite agent-setup --remove claude-code" in proc.stdout.splitlines()
    assert (repo.path / FILE).exists()


def doctor_row(repo, tmp_path, **extra):
    proc = repo.run("doctor", "--offline", "--format", "json", env=env_for(repo, tmp_path, **extra))
    rows = {c["id"]: c for c in json.loads(proc.stdout)}
    return rows["agent-hook"]


def test_doctor_has_one_agent_hook_row_ok_when_set_up_and_working(repo, tmp_path):
    row = doctor_row(repo, tmp_path)
    assert row["status"] == "ok" and "not set up" in row["detail"] and "agent-setup claude-code" in (row["fix"] + row["detail"])
    setup(repo, tmp_path, "claude-code")
    row = doctor_row(repo, tmp_path)
    assert row["status"] == "ok" and "claude-code" in row["detail"] and "self-test passed" in row["detail"]


def test_doctor_warns_for_disable_all_hooks_a_missing_interpreter_and_a_failing_self_test(repo, tmp_path):
    setup(repo, tmp_path, "claude-code")
    path = repo.path / FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["disableAllHooks"] = True
    path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    assert doctor_row(repo, tmp_path)["status"] == "warn" and "disableAllHooks" in doctor_row(repo, tmp_path)["detail"]
    data.pop("disableAllHooks")
    data["hooks"]["PreToolUse"][0]["hooks"][0]["command"] = str(tmp_path / "gone" / "python.exe")
    path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    row = doctor_row(repo, tmp_path)
    assert row["status"] == "warn" and "missing" in row["detail"] and "agent-setup claude-code" in row["fix"]
    data["hooks"]["PreToolUse"][0]["hooks"][0].update(command=sys.executable, args=["-I", str(tmp_path / "gone" / "aigate_lite.py"), "agent-hook", "claude-code"])
    path.write_text(json.dumps(data), encoding="utf-8", newline="\n")
    assert doctor_row(repo, tmp_path)["status"] == "warn"
