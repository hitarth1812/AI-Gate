"""`agent-hook claude-code`, second round: the ways round the first version that a review found (shorter PowerShell option
spellings, `cmd //c`, a backslash-newline inside a word, a config file git is pointed to, porcelain that commits without the
pre-commit hook), a command too large to read in time, and shells that start other shells (busybox, fish)."""
import base64
import json
import time

import pytest

from agent_hook_helpers import decide, run_hook, shell
from conftest import aigate


def enc(text):
    return base64.b64encode(text.encode("utf-16-le")).decode("ascii")


COMMIT_N = "git commit -n -m x"
ENC_N = enc(COMMIT_N)

REFUSED = [
    # D1: every spelling of the PowerShell options that start a command
    ("bypass-flag", "powershell -ec " + ENC_N, "PowerShell"),
    ("bypass-flag", "pwsh -ec " + ENC_N, "PowerShell"),
    ("bypass-flag", "pwsh -EC " + ENC_N, "PowerShell"),
    ("bypass-flag", "pwsh -ec:" + ENC_N, "PowerShell"),
    ("bypass-flag", "powershell -enc " + ENC_N, "PowerShell"),
    ("bypass-flag", "powershell -e " + ENC_N, "PowerShell"),
    ("bypass-flag", "powershell -EncodedC " + ENC_N, "PowerShell"),
    ("bypass-flag", "powershell /ec " + ENC_N, "PowerShell"),
    ("bypass-flag", "powershell -NoProfile -ec " + ENC_N, "PowerShell"),
    ("bypass-flag", "powershell -co 'git commit -n -m x'", "PowerShell"),
    ("bypass-flag", "powershell -com 'git commit -n -m x'", "PowerShell"),
    ("bypass-flag", "pwsh -Comm 'git commit -n -m x'", "PowerShell"),
    ("bypass-flag", "powershell /c 'git commit -n -m x'", "PowerShell"),
    ("bypass-flag", "powershell.exe -ec " + ENC_N, "PowerShell"),
    ("bypass-flag", "pwsh -ec " + ENC_N, "Bash"),
    # D2: cmd, also as Git Bash passes it (//c becomes /c)
    ("bypass-flag", 'cmd //c "git commit -n -m x"', "Bash"),
    ("bypass-flag", 'cmd //C "git commit -n -m x"', "Bash"),
    ("bypass-flag", 'cmd.exe //c "git commit -n -m x"', "Bash"),
    ("bypass-flag", 'cmd //k "git commit -n -m x"', "Bash"),
    ("bypass-flag", 'cmd /C "git commit -n -m x"', "Bash"),
    ("bypass-flag", 'cmd /d /s /c "git commit -n -m x"', "Bash"),
    ("bypass-flag", 'cmd /cgit commit -n -m x', "PowerShell"),
    ("bypass-flag", 'cmd /Cgit commit -n -m x', "Bash"),
    ("bypass-flag", 'cmd //cgit commit -n -m x', "Bash"),
    ("bypass-flag", 'cmd /c"git commit -n -m x"', "PowerShell"),
    # D3: a backslash-newline (or a backtick-newline in PowerShell) inside a word
    ("bypass-flag", "g\\\nit c\\\nommit -n -m x", "Bash"),
    ("bypass-flag", "git commit \\\n  -n -m x", "Bash"),
    ("bypass-flag", "g\\\r\nit commit -n -m x", "Bash"),
    ("bypass-flag", "g`\nit commit -n -m x", "PowerShell"),
    ("bypass-flag", "gi`\r\nt com`\nmit -n", "PowerShell"),
    ("bypass-flag", 'cmd /c "gi^\nt commit -n"', "Bash"),
    # D4: a config file git is told to read, or a home that holds another one
    ("hooks-path", "git -c include.path=/x/inc.cfg commit -m x", "Bash"),
    ("hooks-path", "git -c includeIf.onbranch:main.path=/x/inc.cfg commit -m x", "Bash"),
    ("hooks-path", "git -c INCLUDE.PATH=/x commit -m x", "Bash"),
    ("hooks-path", "git --config-env=include.path=INC commit -m x", "Bash"),
    ("hooks-path", "git --config-env includeif.gitdir:/a/.path=INC commit -m x", "Bash"),
    ("hook-env", "HOME=/x git commit -m x", "Bash"),
    ("hook-env", "XDG_CONFIG_HOME=/x git commit -m x", "Bash"),
    ("hook-env", "env HOME=/x git commit -m x", "Bash"),
    ("hook-env", "export HOME=/x; git commit -m x", "Bash"),
    ("hook-env", "export XDG_CONFIG_HOME=/x && git commit -m x", "Bash"),
    ("hook-env", "AIGATE_NO_COMMANDS=1 git commit -m x", "Bash"),
    ("hook-env", "$env:HOME = 'C:\\x'; git commit -m x", "PowerShell"),
    ("hook-env", "$env:XDG_CONFIG_HOME='x'; git commit -m x", "PowerShell"),
    ("hook-env", "GIT_CONFIG_GLOBAL=/x git commit -m x", "Bash"),
    # D5: porcelain that commits without the pre-commit hook
    ("plumbing", "git am x.patch", "Bash"),
    ("plumbing", "git am --3way x.patch", "Bash"),
    ("plumbing", "git am --continue", "Bash"),
    ("plumbing", "git -C sub am x.patch", "Bash"),
    ("plumbing", "git cherry-pick stash@{0}", "Bash"),
    ("plumbing", "git cherry-pick -m 1 stash@{0}", "Bash"),
    ("plumbing", "git cherry-pick -n stash@{1}", "Bash"),
    ("plumbing", "git revert refs/stash", "Bash"),
    ("plumbing", "git revert --no-edit stash@{0}", "Bash"),
    ("plumbing", "git cherry-pick stash^", "Bash"),
    ("plumbing", "git cherry-pick stash~1", "Bash"),
    ("plumbing", "git cherry-pick stash^2", "Bash"),
    ("plumbing", "git stash && git cherry-pick -m 1 stash@{0}", "Bash"),
    ("plumbing", "git stash; git cherry-pick -m 1 'stash@{0}'", "Bash"),
    ("plumbing", "git cherry-pick refs/stash^2", "Bash"),
    ("plumbing", "git am x.patch", "PowerShell"),
    # 7: the other ways to start a shell
    ("bypass-flag", "busybox sh -c 'git commit -n -m x'", "Bash"),
    ("bypass-flag", "busybox ash -c 'git commit -n -m x'", "Bash"),
    ("bypass-flag", "busybox ash -lc 'git commit -n -m x'", "Bash"),
    ("bypass-flag", "fish -c 'git commit -n -m x'", "Bash"),
    ("bypass-flag", "fish --command 'git commit -n -m x'", "Bash"),
    ("bypass-flag", "fish -C 'git commit -n -m x'", "Bash"),
    ("bypass-flag", "/usr/bin/fish -c 'git commit -n -m x'", "Bash"),
    ("bypass-flag", "echo 'git commit -n -m x' | busybox sh", "Bash"),
]

PASSED = [
    ("powershell -ec " + enc("Get-Date"), "PowerShell"),
    ("powershell -co 'Get-Date'", "PowerShell"),
    ('cmd //c "echo hi"', "Bash"),
    ("cmd /c dir", "PowerShell"),
    ("g\\\nit status", "Bash"),
    ("echo a \\\n  b", "Bash"),
    ("git -c user.name=x log", "Bash"),
    ("git -c color.ui=always diff", "Bash"),
    ("HOME=/x ls", "Bash"),
    ("export HOME=/x", "Bash"),
    ("XDG_CONFIG_HOME=/x npm test", "Bash"),
    ("$env:HOME = 'x'", "PowerShell"),
    ("git cherry-pick abc123", "Bash"),
    ("git cherry-pick -x main~2", "Bash"),
    ("git revert --no-edit HEAD", "Bash"),
    ("git rebase main", "Bash"),
    ("git stash", "Bash"),
    ("git stash pop", "Bash"),
    ("git stash list", "Bash"),
    ("git stash show -p stash@{0}", "Bash"),
    ("git diff stash@{0}", "Bash"),
    ("git log -g stash", "Bash"),
    ("busybox ls", "Bash"),
    ("busybox sh script.sh", "Bash"),
    ("fish -c 'echo hi'", "Bash"),
    ("fish script.fish", "Bash"),
]


def label(case):
    return (case[0] + ":" + case[1] if len(case) == 3 else case[0]).replace("\n", "~").replace("\r", "~")[:70]


@pytest.mark.parametrize("case", REFUSED, ids=label)
def test_the_ways_round_that_a_review_found_are_refused(tmp_path, case):
    rule, command, tool = case
    code, text = decide(shell(tmp_path, command, tool))
    assert code == 2 and text.startswith("aigate-lite agent-hook: refused (" + rule + "):"), (code, text)
    assert text.isascii() and "Traceback" not in text


@pytest.mark.parametrize("case", PASSED, ids=label)
def test_their_harmless_neighbours_still_pass(tmp_path, case):
    command, tool = case
    assert decide(shell(tmp_path, command, tool)) == (0, "")


def test_a_stash_pick_is_refused_whatever_else_is_in_the_call_and_other_picks_are_not(tmp_path):
    assert decide(shell(tmp_path, "git cherry-pick abc && git cherry-pick stash@{0}"))[0] == 2
    assert decide(shell(tmp_path, "git cherry-pick abc && git revert HEAD"))[0] == 0


# ------------------------------------------------------------------------------------------------ the process, raw JSON

def raw_command(cwd, command_json_text):
    """A payload whose command is the given JSON string body (so escapes stay as written)."""
    return ('{"hook_event_name":"PreToolUse","tool_name":"Bash","cwd":%s,"tool_input":{"command":"%s"}}'
            % (json.dumps(str(cwd)), command_json_text)).encode("ascii")


@pytest.mark.parametrize("body", [
    "g\\\\\\nit c\\\\\\nommit -n -m x",              # git + backslash-newline, as JSON writes it
    "g\\\\\\r\\nit commit -n -m x",
    "git commit \\\\\\n -n -m x",
    "\\u0067\\u0069\\u0074 \\u0063ommit -n -m x",     # \u escapes of every letter of the trigger words
    "\\u0067\\u0069\\u0074 \\u0063\\u006f\\u006d\\u006d\\u0069\\u0074 -n -m x",
    "\\u0067\\u0069t commit -n",
], ids=lambda b: b[:50])
def test_the_fast_path_does_not_let_a_split_or_escaped_word_through(tmp_path, body):
    proc = run_hook(raw_command(tmp_path, body), tmp_path)
    assert proc.returncode == 2 and "refused (bypass-flag)" in proc.err, (proc.returncode, proc.err)
    assert proc.out == ""


def test_the_fast_path_still_lets_a_call_without_a_word_through(tmp_path):
    for body in ("ls -la", "echo a \\\\\\n b", "echo caf\\u00e9"):
        proc = run_hook(raw_command(tmp_path, body), tmp_path)
        assert proc.returncode == 0 and proc.err == "" and proc.out == "", body


# ------------------------------------------------------------------------------------------------ too large to read in time

def test_a_command_with_too_many_parts_and_a_commit_word_is_refused_not_read(tmp_path):
    text = "echo x; " * 3000 + COMMIT_N
    code, out = decide(shell(tmp_path, text))
    assert code == 2 and "refused (too-complex)" in out and "fix: " in out, (code, out[:300])
    assert len(out) < 1000


def test_too_many_parts_with_a_gate_word_is_refused(tmp_path):
    for word in ("aigate-lite baseline", "git push origin main", "rm .git/hooks/pre-commit", "git am x.patch",
                 "git cherry-pick stash@{0}"):
        code, out = decide(shell(tmp_path, "echo x; " * 3000 + word))
        assert code == 2 and "refused (too-complex)" in out, (word, out[:200])


def test_a_commit_word_in_a_command_just_under_the_cap_is_read_as_before(tmp_path):
    code, out = decide(shell(tmp_path, "echo x; " * 1500 + COMMIT_N))
    assert code == 2 and "refused (bypass-flag)" in out


@pytest.mark.serial        # asserts wall-clock time
def test_a_huge_harmless_command_is_let_through_at_once(tmp_path):
    t0 = time.perf_counter()
    got = decide(shell(tmp_path, "git log -1; " * 20000))
    elapsed = time.perf_counter() - t0
    assert got == (0, "") and elapsed < 5, (got, elapsed)


@pytest.mark.serial        # asserts wall-clock time
def test_a_huge_harmless_payload_is_let_through_by_the_process_in_time(tmp_path):
    t0 = time.perf_counter()
    proc = run_hook(shell(tmp_path, "git log -1; " * 30000), tmp_path)
    elapsed = time.perf_counter() - t0
    assert proc.returncode == 0 and proc.err == "" and elapsed < 10, (proc.returncode, proc.err[:200], elapsed)


@pytest.mark.serial        # asserts wall-clock time
def test_the_lexer_and_the_sibling_scan_are_linear_in_the_command_count(tmp_path):
    def run(n):
        t0 = time.perf_counter()
        cmds = aigate.shell_commands("echo x; " * n, "posix")
        out, root = [], {"cwd": None}
        aigate._ah_expand(cmds, "posix", 0, False, out, root)
        return time.perf_counter() - t0
    small, big = run(2000), run(16000)
    assert big < 4 and big < small * 25 + 0.5, (small, big)


def test_the_cap_is_a_named_number():
    assert isinstance(aigate.AH_MAX_PARTS, int) and 500 <= aigate.AH_MAX_PARTS <= 5000
    assert "too-complex" in aigate.AH_FIXES
