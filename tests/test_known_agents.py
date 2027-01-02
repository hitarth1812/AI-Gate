"""Codex, Cursor, OpenCode and Cline are recognised by the variable each sets in the shell it starts, by the gate, by the hooks and in the
trailer; hooks written by a version that did not know them keep working."""
import subprocess
import sys

import pytest

from conftest import SCRIPT, aigate
from test_hook_integrity import append, as_agent, hooks_dir, integrity, run_json, stage_one, staged
from trailer_helpers import env as person_env

KNOWN = {"CODEX_THREAD_ID": "codex", "CURSOR_AGENT": "cursor", "OPENCODE": "opencode", "CLINE_ACTIVE": "cline"}


@pytest.mark.parametrize("var", sorted(KNOWN))
def test_the_variable_makes_the_commit_an_agents(repo, var):
    repo.write("n.py", "import foo  # type: ignore\n\nX = foo.X\n")
    repo.add()
    person, agent = repo.check("--offline"), repo.check("--offline", env={var: "1"})
    assert (person["provenance"]["kind"], agent["provenance"]["kind"]) == ("human", "agent")
    assert aigate.detect_provenance({var: "1"}) == ("agent", f"${var}")
    assert aigate.detect_provenance({var: "1", "AIGATE_PROVENANCE": "human"})[0] == "agent"      # it cannot call itself a person
    assert aigate.detect_provenance({var: ""})[0] == "human"


@pytest.mark.parametrize("var", sorted(KNOWN))
def test_the_trailer_names_the_agent(var):
    assert aigate.agent_name(f"${var}", {var: "/home/someone/thread"}) == f"agent={KNOWN[var]}"


def test_a_persons_terminal_in_cursor_is_not_an_agent():
    assert aigate.detect_provenance({"CURSOR_TRACE_ID": "abc", "TERM_PROGRAM": "vscode"})[0] == "human"


@pytest.fixture
def older_hooks(repo, tmp_path):
    """Hooks written by a gate that knows only the first four variables, as 1.0.0rc1 does."""
    text = SCRIPT.read_text(encoding="utf-8")
    names = "".join(f', "{v}"' for v in KNOWN)
    assert text.count(names) >= 2
    old = tmp_path / "older" / "aigate_lite.py"
    old.parent.mkdir()
    old.write_text(text.replace(names, ""), encoding="utf-8", newline="\n")
    proc = subprocess.run([sys.executable, str(old), "install", "--mode", "installed"], cwd=repo.path, env={**repo.env, **person_env(repo)},
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    hook = (hooks_dir(repo) / "pre-commit").read_text(encoding="utf-8")
    assert "CLAUDECODE" in hook and "CODEX_THREAD_ID" not in hook
    return repo


def test_hooks_of_an_older_version_still_match_their_record(older_hooks):
    repo = older_hooks
    stage_one(repo)
    for env in (None, as_agent(repo), person_env(repo, CODEX_THREAD_ID="x"), person_env(repo, CURSOR_AGENT="1")):
        data, proc = run_json(repo, "--staged", env=env)
        assert integrity(data) == [] and proc.returncode == 0, data["findings"]


def test_the_gate_recognises_the_agent_although_the_older_hook_does_not(older_hooks):
    repo = older_hooks
    data, _proc = staged(repo, env=person_env(repo, OPENCODE="1"))
    assert data["provenance"]["kind"] == "agent"


def test_a_changed_hook_of_an_older_version_is_still_found(older_hooks):
    repo = older_hooks
    append(hooks_dir(repo) / "pre-push", "\necho extra\n")
    data, _proc = staged(repo, env=person_env(repo, CLINE_ACTIVE="1"))
    assert integrity(data) == [("gate.hook_modified", "(hook pre-push)", "block")]


def test_new_hooks_know_every_variable(repo):
    proc = repo.run("install", "--mode", "installed", env=person_env(repo))
    assert proc.returncode == 0, proc.stderr
    hook = (hooks_dir(repo) / "pre-commit").read_text(encoding="utf-8")
    assert all(f"${var}" in hook for var in KNOWN)
