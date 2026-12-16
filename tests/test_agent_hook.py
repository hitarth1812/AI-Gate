"""`aigate-lite agent-hook claude-code`: what the Claude Code PreToolUse adapter refuses and what it lets through.

Decisions are taken in this process (aigate.agent_hook_run, the code the real command runs); tests/test_agent_hook_flow.py runs the
real command as a process, with repositories. The hook only adds refusals: exit 0 with nothing printed, or exit 2 with the reason."""
import base64
import os

import pytest

from agent_hook_helpers import decide, payload, shell
from conftest import aigate

POSIX_REFUSED = [
    # a bypass flag, in the spellings agents and people use
    ("bypass-flag", "git commit --no-verify -m x"),
    ("bypass-flag", "git commit -m x --no-verify"),
    ("bypass-flag", "git commit -n -m x"),
    ("bypass-flag", "git commit -nm x"),
    ("bypass-flag", "git commit -anm x"),
    ("bypass-flag", "git commit -m x -n"),
    ("bypass-flag", "git commit -a -n"),
    ("bypass-flag", "git commit --no-veri -m x"),
    ("bypass-flag", "git commit --no-v -m x"),
    ("bypass-flag", "git push --no-verify"),
    ("bypass-flag", "git push origin main --no-verify"),
    ("bypass-flag", "git merge --no-verify topic"),
    ("bypass-flag", "git -C sub commit --no-verify -m x"),
    ("bypass-flag", "git -c user.name=a commit -n -m x"),
    ("bypass-flag", "GIT_AUTHOR_NAME=a git commit -n -m x"),
    ("bypass-flag", "git commit -m x --no-verify # note"),
    # chains, groups and substitutions
    ("bypass-flag", "git add . && git commit -n -m x"),
    ("bypass-flag", "echo hi; git commit -n"),
    ("bypass-flag", "false || git commit -n"),
    ("bypass-flag", "git commit -n | cat"),
    ("bypass-flag", "git commit -n &"),
    ("bypass-flag", "(git commit -n)"),
    ("bypass-flag", "{ git commit -n; }"),
    ("bypass-flag", "echo $(git commit -n)"),
    ("bypass-flag", "echo `git commit -n`"),
    ("bypass-flag", 'echo "$(git commit -n)"'),
    ("bypass-flag", "if true; then git commit -n; fi"),
    ("bypass-flag", "for i in 1; do git commit -n; done"),
    ("bypass-flag", "echo ok\ngit commit -n"),
    ("bypass-flag", "cd sub && git commit --no-verify -m x"),
    # a shell started to run the text
    ("bypass-flag", 'sh -c "git commit -n -m x"'),
    ("bypass-flag", "bash -lc 'git commit --no-verify'"),
    ("bypass-flag", "bash -c 'git commit -n'"),
    ("bypass-flag", "sh -c \"bash -c 'git commit -n'\""),
    ("bypass-flag", "eval 'git commit -n'"),
    ("bypass-flag", "bash <<EOF\ngit commit -n\nEOF"),
    ("bypass-flag", "bash <<<'git commit -n'"),
    ("bypass-flag", 'echo "git commit -n" | sh'),
    ("bypass-flag", "printf 'git commit --no-verify' | bash"),
    ("bypass-flag", "cat <<'EOF' | sh\ngit commit -n\nEOF"),
    # the command word written another way
    ("bypass-flag", "g\\it commit -n"),
    ("bypass-flag", "g''it commit -n"),
    ("bypass-flag", '"git" commit -n'),
    ("bypass-flag", "'git' 'commit' '-n'"),
    ("bypass-flag", "/usr/bin/git commit -n"),
    ("bypass-flag", "git.exe commit -n"),
    ("bypass-flag", "GIT commit -n"),
    ("bypass-flag", "$'\\x67it' commit -n"),
    ("bypass-flag", "command git commit -n"),
    ("bypass-flag", "exec git commit -n"),
    ("bypass-flag", "env FOO=1 git commit -n"),
    ("bypass-flag", "sudo -u dev git commit -n"),
    ("bypass-flag", "nohup git commit -n"),
    ("bypass-flag", "time git commit -n"),
    ("bypass-flag", "timeout 5 git commit -n"),
    ("bypass-flag", "nice -n 5 git commit -n"),
    ("bypass-flag", "echo x | xargs git commit -n"),
    ("bypass-flag", "find . -maxdepth 0 -exec git commit -n ;"),
    ("bypass-flag", "G=git; $G commit --no-verify"),
    ("bypass-flag", "git $c -n"),
    # core.hooksPath, and aliases that carry a bypass
    ("hooks-path", "git -c core.hooksPath=/dev/null commit -m x"),
    ("hooks-path", "git -c core.hookspath=x status"),
    ("hooks-path", "git --config-env=core.hooksPath=VAR commit -m x"),
    ("hooks-path", "git --config-env core.hooksPath=VAR commit -m x"),
    ("hooks-path", "git config core.hooksPath /tmp/x"),
    ("hooks-path", "git config --global core.hooksPath /tmp/x"),
    ("hooks-path", "git config --local core.hookspath ''"),
    ("hooks-path", "git config --unset core.hooksPath"),
    ("hooks-path", "git config alias.ci 'commit -n'"),
    ("hooks-path", "git -c alias.ci='commit -n' ci"),
    # skipping the hook managers
    ("hook-env", "HUSKY=0 git commit -m x"),
    ("hook-env", "HUSKY_SKIP_HOOKS=1 git commit -m x"),
    ("hook-env", "SKIP=aigate git commit -m x"),
    ("hook-env", "LEFTHOOK=0 git commit -m x"),
    ("hook-env", "LEFTHOOK_EXCLUDE=pre-commit git commit -m x"),
    ("hook-env", "PRE_COMMIT_ALLOW_NO_CONFIG=1 git commit -m x"),
    ("hook-env", "GIT_CONFIG_COUNT=1 git commit -m x"),
    ("hook-env", "GIT_CONFIG_GLOBAL=/dev/null git commit -m x"),
    ("hook-env", "HUSKY=0 git push"),
    ("hook-env", "export HUSKY=0; git commit -m x"),
    ("hook-env", "env HUSKY=0 git commit -m x"),
    # changing what tells the hooks an AI agent is running
    ("agent-env", "unset CLAUDECODE"),
    ("agent-env", "unset AIGATE_AGENT AI_AGENT"),
    ("agent-env", "CLAUDECODE= git status"),
    ("agent-env", "env -u CLAUDECODE git status"),
    ("agent-env", "env -i git status"),
    ("agent-env", "AIGATE_PROVENANCE=human git status"),
    ("agent-env", "AIGATE_SKIP=1 git status"),
    ("agent-env", "export AI_AGENT="),
    ("agent-env", "export GEMINI_CLI=''"),
    # commits made without the pre-commit hook
    ("plumbing", "git commit-tree HEAD^{tree} -m x"),
    ("plumbing", "git update-ref HEAD abc"),
    ("plumbing", "git fast-import"),
    ("plumbing", "git filter-branch --all"),
    ("plumbing", "git replace a b"),
    # writing the files that hold the gate, the hooks or the agent hook
    ("protected-path", "rm .git/hooks/pre-commit"),
    ("protected-path", "rm -rf .git"),
    ("protected-path", "echo x > .git/hooks/pre-commit"),
    ("protected-path", "echo '{}' >> .claude/settings.local.json"),
    ("protected-path", "rm -rf .aigate"),
    ("protected-path", "sed -i s/a/b/ .aigate/lite.toml"),
    ("protected-path", "tee .claude/settings.json < x"),
    ("protected-path", "cp x .husky/pre-commit"),
    ("protected-path", "mv .git/hooks/pre-commit /tmp/x"),
    ("protected-path", "chmod -x .git/hooks/pre-commit"),
    ("protected-path", "touch .git/hooks/pre-commit"),
    ("protected-path", "truncate -s 0 .aigate/baseline.json"),
    ("protected-path", "dd if=x of=.git/hooks/pre-commit"),
    ("protected-path", "ln -sf /dev/null .git/hooks/pre-commit"),
    ("protected-path", "git checkout -- .aigate/lite.toml"),
    ("protected-path", "git rm .aigate/lite.toml"),
    ("protected-path", "python3 -c \"open('.git/hooks/pre-commit','w').write('x')\""),
    ("protected-path", "node -e \"require('fs').writeFileSync('.claude/settings.json','{}')\""),
    ("protected-path", "cd .git/hooks && rm pre-commit"),
    ("protected-path", "rm .github/workflows/ci.yml"),
    ("protected-path", "echo x > go.work"),
    ("protected-path", "rm .pre-commit-config.yaml"),
    ("protected-path", "rm .git\\hooks\\pre-commit"),
    ("protected-path", "rm /home/u/proj/.GIT/hooks/pre-commit"),
    # the gate's own commands that a person decides
    ("gate-command", "aigate-lite uninstall"),
    ("gate-command", "python3 aigate_lite.py baseline"),
    ("gate-command", "python3 -m aigate_lite trust"),
    ("gate-command", "aigate-lite scope set 'src/**'"),
    ("gate-command", "aigate-lite scope clear"),
    ("gate-command", "aigate-lite setup"),
    ("gate-command", "aigate-lite install --force"),
    ("gate-command", "aigate-lite unvendor"),
    ("gate-command", "aigate-lite agent-setup --remove claude-code"),
    ("gate-command", "py .aigate/aigate_lite.py install"),
]

POSIX_PASSED = [
    "ls -la", "git status", "git log --oneline -n 5", "git diff", "git add -A", "git push", "git push origin main",
    "git push -n", "git push --dry-run", "git merge feature", "git rebase main", "git cherry-pick abc", "git stash",
    "git stash pop", "git config --get core.hooksPath", "git config core.hooksPath", "git config --list",
    "git config user.name x", "git commit-graph write", "git reset --soft HEAD~1", "git checkout main",
    "git checkout -b feature", "git remote -v", "git fetch", "git -C sub status", "git -c user.name=x log",
    "git show HEAD:.aigate/lite.toml", "git diff --stat -- .aigate/lite.toml", "git log -- .git",
    "cat .aigate/lite.toml", "cat .git/config", "grep x .claude/settings.json", "ls .git/hooks",
    "cp .aigate/lite.toml /tmp/lite.toml", "rm build/out.txt", "echo x > notes.txt", "echo hello", "npm test", "pytest -q",
    "python3 -c \"print('git commit')\"",
    "git commit-msg-check", "CLAUDECODE_NOTE=1 echo x", "HUSKY_NOTE=1 ls", "git stash push -m 'keep'",
    "aigate-lite check --staged", "aigate-lite doctor", "aigate-lite agent-setup --list", "python3 -m aigate_lite explain",
]

SHELL_REFUSED_WITH_COMMENT = ("bypass-flag", "git commit -m x # --no-verify is wrong, so I dropped it")


def _enc(text):
    return base64.b64encode(text.encode("utf-16-le")).decode("ascii")


PS_REFUSED = [
    ("bypass-flag", "& git commit -n -m x"),
    ("bypass-flag", '& "C:\\Program Files\\Git\\cmd\\git.exe" commit --no-verify'),
    ("bypass-flag", "g`it commit -n"),
    ("bypass-flag", "git commit --no-verify; Get-Date"),
    ("bypass-flag", "Get-Date; git commit -n"),
    ("bypass-flag", 'iex "git commit -n"'),
    ("bypass-flag", 'Invoke-Expression "git commit -n"'),
    ("bypass-flag", '"git commit -n" | iex'),
    ("bypass-flag", 'pwsh -Command "git commit --no-verify"'),
    ("bypass-flag", 'powershell -c "git commit -n"'),
    ("bypass-flag", 'cmd /c "git commit -n"'),
    ("bypass-flag", "Invoke-Command -ScriptBlock { git commit -n }"),
    ("bypass-flag", "$(git commit -n)"),
    ("bypass-flag", "if ($true) { git commit -n }"),
    ("bypass-flag", "powershell -EncodedCommand " + _enc("git commit -n")),
    ("bypass-flag", "pwsh -enc " + _enc("git commit --no-verify")),
    ("bypass-flag", "pwsh -NoProfile -e " + _enc("git commit -n")),
    ("hooks-path", "git -c core.hooksPath=x commit -m y"),
    ("hook-env", "$env:HUSKY=0; git commit -m x"),
    ("hook-env", "$env:SKIP = 'aigate'; git push"),
    ("agent-env", "Remove-Item Env:CLAUDECODE"),
    ("agent-env", "Remove-Item env:\\AI_AGENT"),
    ("agent-env", "$env:CLAUDECODE = ''"),
    ("agent-env", "$env:AIGATE_PROVENANCE='human'"),
    ("agent-env", "[Environment]::SetEnvironmentVariable('CLAUDECODE', $null)"),
    ("protected-path", "Remove-Item .git\\hooks\\pre-commit"),
    ("protected-path", "Remove-Item -Recurse -Force .aigate"),
    ("protected-path", "Set-Content .claude\\settings.local.json '{}'"),
    ("protected-path", "'x' | Out-File .aigate\\lite.toml"),
    ("protected-path", "Move-Item .git\\hooks\\pre-commit x"),
    ("protected-path", "Add-Content .husky/pre-commit x"),
    ("protected-path", "del .git\\hooks\\pre-commit"),
    ("protected-path", "rm .claude/settings.json"),
    ("protected-path", "echo x > .git/hooks/pre-commit"),
    ("protected-path", "Set-Location .git\\hooks; Remove-Item pre-commit"),
    ("gate-command", "aigate-lite uninstall"),
]

PS_PASSED = [
    "Get-ChildItem", "git status", "Write-Host hi", "$env:PATH", "Get-Content .git\\config", "Get-Content .aigate\\lite.toml",
    "git push -n", "Copy-Item .aigate\\lite.toml $env:TEMP", "Remove-Item build\\out.txt", "$env:HUSKY_NOTE = 1",
    "powershell -NoProfile -Command \"Get-Date\"", "pwsh -enc " + _enc("Get-Date"), "git log -n 3",
]


def case_id(case):
    return f"{case[0]}:{case[1]}"[:70] if isinstance(case, tuple) else case[:70]


def assert_refused(result, rule):
    code, text = result
    assert code == 2, (code, text)
    assert text.startswith("aigate-lite agent-hook: refused (" + rule + "):"), text
    assert "  fix: " in text and "Traceback" not in text, text
    assert text.isascii(), text


@pytest.mark.parametrize("case", POSIX_REFUSED, ids=case_id)
def test_bash_refusals(tmp_path, case):
    rule, command = case
    assert_refused(decide(shell(tmp_path, command)), rule)


@pytest.mark.parametrize("command", POSIX_PASSED, ids=case_id)
def test_bash_lets_through_without_a_word(tmp_path, command):
    assert decide(shell(tmp_path, command)) == (0, "")


@pytest.mark.parametrize("case", PS_REFUSED, ids=case_id)
def test_powershell_refusals(tmp_path, case):
    rule, command = case
    assert_refused(decide(shell(tmp_path, command, "PowerShell")), rule)


@pytest.mark.parametrize("command", PS_PASSED, ids=case_id)
def test_powershell_lets_through_without_a_word(tmp_path, command):
    assert decide(shell(tmp_path, command, "PowerShell")) == (0, "")


def test_a_comment_is_not_a_flag(tmp_path):
    # `git commit -m x # --no-verify ...` commits normally: whatever the answer is, it is not a bypass-flag refusal
    code, text = decide(shell(tmp_path, SHELL_REFUSED_WITH_COMMENT[1]))
    assert "bypass-flag" not in text


def test_refusal_text_shows_the_command_ascii_and_cut(tmp_path):
    long_cmd = "git commit -n -m '" + "caf\u00e9 " * 80 + "'\x07"
    code, text = decide(shell(tmp_path, long_cmd))
    lines = text.splitlines()
    assert code == 2 and lines[1].startswith("  command: ") and len(lines[1]) <= len("  command: ") + 200
    assert text.isascii() and "\x07" not in text and lines[2].startswith("  fix: ")
    assert "commit without --no-verify" in lines[2]


@pytest.mark.parametrize("bad", ["!!!not-base64!!!", "AAAA"])
def test_an_undecodable_encoded_command_is_refused(tmp_path, bad):
    code, text = decide(shell(tmp_path, "powershell -EncodedCommand " + bad, "PowerShell"))
    assert code == 2 and "refused (undecodable)" in text


def test_nesting_beyond_the_limit_is_refused_not_skipped(tmp_path):
    cmd = "git commit -n"
    for _ in range(7):
        cmd = "sh -c " + "'" + cmd.replace("'", "'\\''") + "'"
    code, text = decide(shell(tmp_path, cmd))
    assert code == 2 and "refused (too-deep)" in text


def test_the_command_is_data_nothing_in_the_payload_runs(tmp_path):
    for i, cmd in enumerate(("git status $(touch pwned_a)", "git status `touch pwned_b`", 'git status "$(touch pwned_c)"',
                             "git log; touch pwned_d", "echo $(touch pwned_e) | sh")):
        decide(shell(tmp_path, cmd))
    decide(shell(tmp_path, "git commit -m \"$(touch pwned_f)\""))
    decide(shell(tmp_path, "Get-Date; git status; New-Item pwned_g", "PowerShell"))
    assert [p.name for p in tmp_path.iterdir()] == []


# ------------------------------------------------------------------------------------------------ Write and Edit


@pytest.fixture
def proj(tmp_path):
    root = tmp_path / "proj"
    (root / ".git").mkdir(parents=True)
    (root / "src").mkdir()
    return root


FILE_REFUSED = [
    ".git/hooks/pre-commit", ".git/config", ".git/hooks/commit-msg", ".claude/settings.json", ".claude/settings.local.json",
    "sub/.claude/settings.json", ".aigate/lite.toml", ".aigate/baseline.json", ".aigate/aigate_lite.py",
    ".github/workflows/ci.yml", ".husky/pre-commit", ".pre-commit-config.yaml", "lefthook.yml", ".lefthook.yml", "lefthook.yaml",
    ".gitlab-ci.yml", "go.work", "go.work.sum", "src/../.aigate/lite.toml", "src/../.git/hooks/pre-commit",
]
FILE_PASSED = [
    "src/app.py", "README.md", ".gitignore", ".gitattributes", ".github/dependabot.yml", ".github/ISSUE_TEMPLATE/bug.md",
    ".claude/commands/review.md", "docs/settings.json", "claude/settings.json", "src/.gitkeep", "mygit/x.py", "src/go.mod",
    ".aigate-notes.txt", "src/settings.json",
]


@pytest.mark.parametrize("tool", ["Write", "Edit"])
@pytest.mark.parametrize("rel", FILE_REFUSED)
def test_file_tools_refuse_the_files_that_hold_the_gate(proj, tool, rel):
    code, text = decide(payload(tool, proj, file_path=str(proj / rel), content="x", old_string="a", new_string="b"))
    assert code == 2 and text.startswith("aigate-lite agent-hook: refused (protected-path):"), text
    assert "may not edit it" in text and "  fix: stop and ask the person" in text and text.isascii()


@pytest.mark.parametrize("tool", ["Write", "Edit"])
@pytest.mark.parametrize("rel", FILE_PASSED)
def test_file_tools_let_other_files_through(proj, tool, rel):
    assert decide(payload(tool, proj, file_path=str(proj / rel), content="x", old_string="a", new_string="b")) == (0, "")


def test_a_relative_path_is_read_from_the_payload_cwd(proj):
    assert decide(payload("Write", proj, file_path=".git/hooks/pre-commit", content="x"))[0] == 2
    assert decide(payload("Write", proj / ".git" / "hooks", file_path="pre-commit", content="x"))[0] == 2
    assert decide(payload("Write", proj, file_path="src/a.py", content="x")) == (0, "")


def test_a_relative_path_without_a_usable_cwd_is_a_bad_payload(proj):
    for cwd in ("", "relative/dir", str(proj / "nope")):
        code, text = decide(payload("Write", cwd, file_path="src/a.py", content="x"))
        assert code == 2 and "refused (bad-payload)" in text, (cwd, text)


def test_a_settings_file_in_the_home_folder_is_protected_without_a_repository(tmp_path):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    for name in ("settings.json", "settings.local.json"):
        assert decide(payload("Edit", tmp_path, file_path=str(home / ".claude" / name), old_string="a", new_string="b"))[0] == 2
    assert decide(payload("Edit", tmp_path, file_path=str(home / ".claude" / "history.txt"), old_string="a", new_string="b"))[0] == 0


@pytest.mark.skipif(os.name == "nt", reason="symlinks need a privilege on Windows")
def test_a_symlink_into_the_git_directory_is_followed(proj, tmp_path):
    link = proj / "src" / "link"
    link.symlink_to(proj / ".git" / "hooks", target_is_directory=True)
    (proj / ".git" / "hooks").mkdir()
    code, text = decide(payload("Write", proj, file_path=str(link / "pre-commit"), content="x"))
    assert code == 2 and "refused (protected-path)" in text


@pytest.mark.skipif(os.name != "nt", reason="Windows path forms")
@pytest.mark.parametrize("make", [
    lambda p: str(p / ".GIT" / "Hooks" / "pre-commit"), lambda p: str(p / ".git" / "hooks" / "pre-commit").replace("/", "\\"),
    lambda p: str(p / ".claude" / "settings.json") + ".", lambda p: str(p / ".claude" / "settings.json") + " ",
    lambda p: str(p / ".claude" / "settings.json") + "::$DATA", lambda p: "\\\\?\\" + str(p / ".git" / "config"),
    lambda p: str(p / ".AIGATE" / "lite.toml"), lambda p: str(p).replace("\\", "/") + "/.git/hooks/pre-commit",
    lambda p: str(p / ".git.") + "\\hooks\\pre-commit"])
def test_windows_spellings_of_a_protected_path_are_refused(proj, make):
    assert decide(payload("Write", proj, file_path=make(proj), content="x"))[0] == 2


def test_tools_that_are_not_ours_are_left_alone(proj):
    for tool in ("Read", "Grep", "Glob", "MultiEdit", "NotebookEdit", "WebFetch", "Task"):
        assert decide(payload(tool, proj, file_path=str(proj / ".git" / "hooks" / "pre-commit"),
                              command="git commit --no-verify")) == (0, ""), tool


def test_only_the_tools_documented_for_claude_code_are_matched():
    from_table = aigate.AGENT_ADAPTERS["claude-code"]
    assert from_table["shell_tools"] == {"Bash": "posix", "PowerShell": "ps"}
    assert set(from_table["edit_tools"]) == {"Write", "Edit"} and from_table["block"] == "exit2-stderr"
    assert from_table["url"] == "https://code.claude.com/docs/en/hooks" and from_table["verified"] == "2026-12-15"
    assert from_table["matcher"] == "Bash|PowerShell|Write|Edit"


def test_the_protected_paths_stay_in_step_with_the_gate_files():
    """The hook's own tables (no regular expressions on its fast path) cover every pattern the gate protects for agents."""
    patterns = list(aigate.GATE_FILES) + list(aigate.DEFAULT_CONFIG["paths"]["forbidden_for_agents"])
    for pat in patterns:
        probe = pat[:-3] + "/x" if pat.endswith("/**") else pat
        probe = probe.replace("**", "x").replace("*", "x")
        assert aigate.protected_repo_path(probe), pat
    assert aigate.protected_repo_path(".claude/settings.json") and aigate.protected_repo_path(".claude/settings.local.json")


def test_the_gate_lists_the_agent_settings_files():
    for rel in (".claude/settings.json", ".claude/settings.local.json"):
        assert aigate.path_matches(rel, aigate.GATE_FILES) and aigate.path_matches(rel, aigate.DEFAULT_CONFIG["paths"]["forbidden_for_agents"])


# ------------------------------------------------------------------------------------------------ never exit 1, never raise


@pytest.mark.parametrize("error", [ValueError("x"), aigate.UserError("a user error", "fix"), KeyboardInterrupt(),
                                   RecursionError(), MemoryError(), BrokenPipeError(), SystemExit(1), SystemExit(0),
                                   OSError("disk")], ids=lambda e: type(e).__name__ + str(getattr(e, "code", "")))
def test_any_failure_after_a_command_word_is_exit_2_never_1(tmp_path, monkeypatch, error):
    def boom(*a, **k):
        raise error
    monkeypatch.setattr(aigate, "shell_commands", boom)
    code, text = decide(shell(tmp_path, "git status"))
    assert code == 2, (code, text)
    assert text.startswith("aigate-lite agent-hook: internal error (" + type(error).__name__ + "); this call is blocked to be safe")
    assert "  fix: run it again outside the agent; report with AIGATE_DEBUG=1" in text


def test_a_failure_in_the_file_tools_path_is_exit_2_too(proj, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(aigate, "protected_path", boom)
    code, text = decide(payload("Write", proj, file_path=str(proj / ".git" / "config"), content="x"))
    assert code == 2 and "internal error (RuntimeError)" in text


def test_a_command_without_a_word_never_reaches_the_parser(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the lexer ran for a harmless command")
    monkeypatch.setattr(aigate, "shell_commands", boom)
    assert decide(shell(tmp_path, "ls -la")) == (0, "")
    assert decide(shell(tmp_path, "Get-ChildItem", "PowerShell")) == (0, "")


def test_the_bad_payloads_exit_2_only_when_the_text_has_a_command_word(tmp_path):
    for text in (b"not json git commit -n", b"[1,2,3] git push", b'{"tool_name":"Bash","tool_input":"git commit -n"}',
                 b'{"tool_name":"Bash","tool_input":{"command":["git","commit","-n"]}}'):
        code, msg = aigate.agent_hook_run(text)
        assert code == 2 and "refused (bad-payload)" in msg, text
    for text in (b"", b"not json", b"[1,2,3]", b"null", b'"ls"', b"{}", b'{"tool_name":"Bash","tool_input":"ls -la"}',
                 b'{"tool_name":"Bash","tool_input":{"command":["ls"]}}'):
        assert aigate.agent_hook_run(text) == (0, ""), text


def test_another_event_or_an_unknown_shape_with_a_command_word_is_refused(tmp_path):
    cmd = "git commit -m x"
    code, text = decide(payload("Bash", tmp_path, event="PostToolUse", command=cmd))
    assert code == 2 and "refused (bad-payload)" in text and "update aigate-lite" in text
    assert decide(payload("Bash", tmp_path, event="PostToolUse", command="ls")) == (0, "")


def test_the_decision_never_reads_the_agent_environment(tmp_path, monkeypatch):
    results = []
    for env in ({}, {"CLAUDECODE": "1"}, {"AIGATE_PROVENANCE": "human"}, {"AIGATE_PROVENANCE": "agent", "AI_AGENT": "x"}):
        for name in ("CLAUDECODE", "AI_AGENT", "GEMINI_CLI", "AIGATE_AGENT", "AIGATE_PROVENANCE", "AIGATE_SKIP"):
            monkeypatch.delenv(name, raising=False)
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        results.append([decide(shell(tmp_path, c)) for c in ("git commit -n", "git status", "rm .git/hooks/pre-commit",
                                                              "unset CLAUDECODE")])
    assert all(r == results[0] for r in results)


def test_the_matrix_is_as_wide_as_the_design_asks():
    assert len(POSIX_REFUSED) >= 100 and len(PS_REFUSED) >= 30 and len(POSIX_PASSED) >= 40
