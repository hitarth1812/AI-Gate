"""Shared by tests/test_agent_hook.py, tests/test_agent_hook_flow.py and tests/test_agent_setup.py: the recorded Claude Code PreToolUse
payload shapes (tests/fixtures/agent_hook), the hook run as a real process and in-process, and the environments of a person and
of an AI agent."""
import json
import os
import subprocess
import sys
from pathlib import Path

from cache_helpers import clean_env
from conftest import SCRIPT, aigate

FIXTURE = Path(__file__).with_name("fixtures") / "agent_hook" / "claude_code_pretooluse.json"
SPEC = json.loads(FIXTURE.read_text(encoding="utf-8"))
AGENT_VARS = ("CLAUDECODE", "AI_AGENT", "GEMINI_CLI", "AIGATE_AGENT", "CODEX_THREAD_ID", "CURSOR_AGENT", "OPENCODE", "CLINE_ACTIVE",
              "AIGATE_PROVENANCE", "AIGATE_SKIP", "PYTHONIOENCODING")


def payload(tool, cwd, event="PreToolUse", **tool_input):
    """A payload with the field set the hooks reference lists for PreToolUse; `tool_input` replaces the recorded one."""
    base = dict(SPEC["common"], cwd=str(cwd), hook_event_name=event)
    return {**base, "tool_name": tool, "tool_input": tool_input, "tool_use_id": "toolu_test"}


def shell(cwd, command, tool="Bash"):
    return payload(tool, cwd, command=command, description="test", run_in_background=False)


def raw_of(obj) -> bytes:
    return obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode("utf-8")


def decide(obj):
    """(exit code, stderr text) of the whole decision, in this process (the same code the real run uses)."""
    return aigate.agent_hook_run(raw_of(obj))


def person_env(repo, **extra):
    """A person's run: no agent variable, the CI variables empty."""
    return clean_env(repo, **{**{k: "" for k in AGENT_VARS}, **extra})


def run_hook(obj, cwd, env=None, args=("agent-hook", "claude-code")):
    """The real command as a process: python aigate_lite.py agent-hook claude-code, the payload on stdin. Text results."""
    run_env = {k: v for k, v in os.environ.items() if k not in AGENT_VARS and not k.startswith("AIGATE_")}
    run_env.update(env or {})
    proc = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=str(cwd), env=run_env, input=raw_of(obj),
                          capture_output=True)
    proc.out = proc.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    proc.err = proc.stderr.decode("utf-8", "replace").replace("\r\n", "\n")
    return proc


def hook_in_repo(repo, command, tool="Bash", env=None, who="person"):
    """The hook as a process in a test repository; `who` only changes the ENVIRONMENT, which the hook never reads."""
    extra = {"person": {"AIGATE_PROVENANCE": "human"}, "agent": {"CLAUDECODE": "1"}, "bare": {}}[who]
    return run_hook(shell(repo.path, command, tool), repo.path, env={**clean_env(repo), **extra, **(env or {})})
