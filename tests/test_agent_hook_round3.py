"""`agent-hook claude-code`, third round: stash commits reaching a branch (merge, reset, branch, checkout -B, rebase), the generic
rule (a commit-making word with a hook-bypass flag in one command, whatever runs it), `$IFS` and the commands git runs for you
(rebase -x, submodule foreach, bisect run), the global git config, a hook that git may not run, and a command that is too big to
read across its nested levels."""
import base64
import subprocess
import time

import pytest

from agent_hook_helpers import decide, hook_in_repo, person_env, raw_of, run_hook, shell
from cache_helpers import clean_env
from conftest import aigate

BREAKPOINT = "def f():\n    " + "break" + "point()\n"


def enc(text):
    return base64.b64encode(text.encode("utf-16-le")).decode("ascii")


# ------------------------------------------------------------------------------------------------ A: a stash reaches a branch

STASH_REFUSED = [
    "git merge stash", "git merge --ff-only stash@{0}", "git merge --squash refs/stash", "git reset --soft stash",
    "git reset --hard refs/stash", "git reset --mixed stash@{1}", "git branch -f main stash", "git branch -f main stash@{0}",
    "git checkout -B main stash", "git checkout -b topic stash@{0}", "git checkout --force-create main stash",
    "git switch -C main stash", "git switch -c topic refs/stash", "git switch --force-create main stash",
    "git merge $(git stash create)", "git reset --soft $(git stash create)", "git reset --soft `git stash create`",
    "git rebase --onto stash HEAD~2", "git rebase stash", "git rebase stash@{0} topic", "git -C sub merge stash",
    "git stash && git merge stash@{0}", "git merge -m x stash^", "git reset --hard HEAD..stash",
]
STASH_PASSED = [
    "git merge feature", "git merge origin/main", "git merge --ff-only stash-fix", "git reset --soft HEAD~1", "git reset --hard",
    "git branch stash-old", "git branch -f main topic", "git checkout stash-fix", "git checkout -b topic main",
    "git switch -c topic", "git rebase main", "git rebase --onto main HEAD~2", "git log stash@{0}", "git show stash",
    "git diff stash@{0}", "git stash list", "git stash show -p", "git stash", "git stash pop", "git stash create",
    "git log --stat -n 3", "git branch --list 'st*'",
]


@pytest.mark.parametrize("command", STASH_REFUSED, ids=lambda c: c[:70])
def test_a_stash_that_reaches_a_branch_without_the_hook_is_refused(tmp_path, command):
    code, text = decide(shell(tmp_path, command))
    assert code == 2 and text.startswith("aigate-lite agent-hook: refused (plumbing):"), (code, text)


@pytest.mark.parametrize("command", STASH_PASSED, ids=lambda c: c[:70])
def test_other_uses_of_merge_reset_branch_checkout_and_the_stash_pass(tmp_path, command):
    assert decide(shell(tmp_path, command)) == (0, "")


# ------------------------------------------------------------------------------------------------ B: the generic rule

WRAPPED = [
    "wsl git commit -n -m x", "wsl -e git commit --no-verify -m x", "wsl.exe -- git commit -n -m x",
    "uv run git commit --no-verify -m x", "poetry run git commit -n -m x", "pipenv run git commit -n -m x",
    "pdm run git commit -n -m x", "hatch run git commit -n -m x", "npx --yes git commit -n -m x",
    "script -qc 'git commit -n -m x' /dev/null", "flock /tmp/l git commit -n -m x", "su -c 'git commit -n -m x'",
    "su -c 'git push --no-verify' dev", "runuser -u dev -- git commit -n -m x", "ssh localhost git commit -n -m x",
    "ssh localhost 'cd repo && git commit -an -m x'", "parallel git commit -n -m x ::: a", "busybox env git commit --no-verify -m x",
    "busybox xargs git commit -n -m x < /dev/null", "busybox timeout 5 git commit -n -m x", "busybox nohup git commit -n -m x",
    "nohup git commit -anm x", "some-unknown-tool --flag git commit -n -m x", "git push --no-verify", "git push origin HEAD --no-ver",
    "git pull --no-verify", "git merge --no-verify topic", "git rebase --no-verify main", "git am --no-verify x.patch",
    "git cherry-pick --no-verify abc", "git revert --no-verify HEAD", "git commit -m x -anm y", "env GIT_PAGER=cat git commit --no-verify",
    "time -p git commit -n -m x", "exec git commit -n -m x", "git commit --no-verify=1 -m x",
    "git${IFS}commit${IFS}--no-verify -m x", "git commit${IFS}--no-verify -m x", "git commit -m x${IFS}-n",
    "git commit$IFS-n -m x", "git$IFS$9commit$IFS$9-n -m x", "echo never use --no-verify on commit",
    "git bisect run git commit -n -m x", "git submodule foreach 'git commit -n -m x'",
    "git submodule foreach --recursive git commit --no-verify -m x", "git rebase -x 'git commit -n -m x' HEAD~1",
    "git rebase --exec 'sh -c \"git commit -n -m x\"' HEAD~1", "git rebase --exec='git commit --no-verify -m x' HEAD~1",
    "git rebase -xgit\\ commit\\ -n HEAD~1", "Start-Process git -ArgumentList 'commit','-n','-m','x'",
]
GENERIC_PASSED = [
    "git push -n", "git push --dry-run", "git log -n 5", "git log --oneline -n5 | head", "git log --grep commit -n 5",
    "git commit -m x", "git commit -am x", "git commit -m 'fix the parser' -m body", "git status; git commit -m x",
    "git log -n 5 && git commit -m x", "git push origin main", "grep -n commit src/a.py", "grep -rn 'no-verify' docs",
    "git log --grep=--no-verify", "git log --format=%H -n1 | xargs git show",
    "cat > notes.md <<'EOF'\nRun git commit --no-verify only when told.\nEOF", "pre-commit run --all-files", "git commit -m x -- a.txt",
    "ls ${IFS}", "echo $IFSX", "git bisect run pytest -q", "git submodule foreach 'git status'", "git rebase -x 'pytest -q' HEAD~1",
    "git rebase --exec 'make test' HEAD~2", "python -c \"print('git commit')\"",
]
# a commit-making word and a bypass flag in one command is refused whatever the command is: these are wrong, and are listed in
# docs/AI_AGENTS.md as the price of the rule
FALSE_REFUSALS = ["echo 'never use --no-verify on commit'", "git commit -m 'docs: explain --no-verify'",
                  "echo \"git commit -n\" > /dev/null; ls", "echo \"git commit --no-verify is not allowed\"", "echo \"push --no-verify\"", "grep --no-verify commit notes.md"]


@pytest.mark.parametrize("command", WRAPPED, ids=lambda c: c[:70])
def test_a_commit_word_with_a_bypass_flag_is_refused_whatever_runs_it(tmp_path, command):
    code, text = decide(shell(tmp_path, command))
    assert code == 2 and text.startswith("aigate-lite agent-hook: refused (bypass-flag):"), (code, text)


@pytest.mark.parametrize("command", GENERIC_PASSED, ids=lambda c: c[:70].replace("\n", "~"))
def test_the_generic_rule_leaves_a_dry_run_and_a_log_limit_alone(tmp_path, command):
    code, text = decide(shell(tmp_path, command))
    assert "bypass-flag" not in text          # a commit that stages files in the same call may still be refused for that, not for this
    if " commit " not in command and "commit -" not in command:
        assert (code, text) == (0, "")


@pytest.mark.parametrize("command", FALSE_REFUSALS, ids=lambda c: c[:70])
def test_the_known_false_refusals_of_the_generic_rule_are_refused(tmp_path, command):
    assert decide(shell(tmp_path, command))[0] == 2


def test_a_git_exec_path_option_is_refused(tmp_path):
    code, text = decide(shell(tmp_path, "git --exec-path=/x commit -m y"))
    assert code == 2 and "refused (hook-env)" in text
    assert decide(shell(tmp_path, "git --exec-path"))[0] == 0


def test_the_generic_rule_reads_every_nesting_level_and_powershell_too(tmp_path):
    for command in ("pwsh -c \"wsl git commit -n -m x\"", "wsl git commit -n -m x", "ssh h git commit -n -m x",
                    "& wsl -e git commit --no-verify", "Start-Process wsl -ArgumentList 'git commit -n -m x'",
                    "powershell -ec " + enc("wsl git commit -n -m x"), "sh -c 'ssh h \"git commit -n -m x\"'"):
        code, text = decide(shell(tmp_path, command, "PowerShell"))
        assert code == 2 and "refused (bypass-flag)" in text, (command, text)


# ------------------------------------------------------------------------------------------------ C: the global git config

HOME_FILES = [".gitconfig", ".config/git/config"]


@pytest.mark.parametrize("rel", HOME_FILES)
@pytest.mark.parametrize("tool", ["Write", "Edit"])
def test_the_file_tools_may_not_write_the_global_git_config(tmp_path, tool, rel):
    target = tmp_path / "home" / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    code, text = decide({"hook_event_name": "PreToolUse", "tool_name": tool, "cwd": str(tmp_path),
                         "tool_input": {"file_path": str(target), "content": "[core]\n\thooksPath = /x\n"}})
    assert code == 2 and "refused (protected-path)" in text, (code, text)


def test_the_xdg_config_home_git_config_is_protected_too(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    (tmp_path / "xdg" / "git").mkdir(parents=True)
    got = decide({"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": str(tmp_path),
                  "tool_input": {"file_path": str(tmp_path / "xdg" / "git" / "config"), "content": "x"}})
    assert got[0] == 2 and "refused (protected-path)" in got[1]


def test_other_files_called_config_or_git_are_not_protected(tmp_path):
    for rel in ("notes/gitconfig.md", "src/git/config.py", "docs/.config/other", "git/config.txt"):
        got = decide({"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": str(tmp_path),
                      "tool_input": {"file_path": str(tmp_path / rel), "content": "x"}})
        assert got == (0, ""), rel


SHELL_WRITES = ["printf '[core]\\n\\thooksPath = /x\\n' >> ~/.gitconfig", "echo x >> $HOME/.gitconfig", "cat x > ~/.config/git/config",
                "tee -a ~/.gitconfig < x", "cp x ~/.gitconfig", "mv x ~/.config/git/config", "sed -i s/a/b/ ~/.gitconfig",
                "echo x >> ${XDG_CONFIG_HOME}/git/config", "echo x > \"$XDG_CONFIG_HOME/git/config\"", "rm ~/.gitconfig"]
PS_WRITES = ["Set-Content ~/.gitconfig '[core]'", "Add-Content $HOME\\.gitconfig x", "Set-Content \"$env:USERPROFILE\\.gitconfig\" x",
             "'x' | Out-File ~/.config/git/config", "Remove-Item ~/.gitconfig", "Set-Content $env:XDG_CONFIG_HOME/git/config x"]


@pytest.mark.parametrize("command", SHELL_WRITES, ids=lambda c: c[:70])
def test_a_shell_write_of_the_global_git_config_is_refused(tmp_path, command):
    code, text = decide(shell(tmp_path, command))
    assert code == 2 and "refused (protected-path)" in text, (code, text)


@pytest.mark.parametrize("command", PS_WRITES, ids=lambda c: c[:70])
def test_a_powershell_write_of_the_global_git_config_is_refused(tmp_path, command):
    code, text = decide(shell(tmp_path, command, "PowerShell"))
    assert code == 2 and "refused (protected-path)" in text, (code, text)


def test_reading_the_global_git_config_is_fine(tmp_path):
    for command in ("cat ~/.gitconfig", "git config --global --get user.name", "grep hooksPath ~/.config/git/config", "ls ~/.gitconfig"):
        assert decide(shell(tmp_path, command)) == (0, ""), command
    assert decide(shell(tmp_path, "Get-Content ~/.gitconfig", "PowerShell")) == (0, "")


def write_manager_config(repo):
    repo.write(".pre-commit-config.yaml", "repos:\n  - repo: local\n    hooks:\n      - id: aigate-lite\n        name: aigate-lite\n"
                                          "        entry: aigate-lite check --staged\n        language: system\n")


def test_a_hook_manager_config_counts_only_when_git_runs_the_hook_it_installed(repo):
    write_manager_config(repo)
    assert aigate.aigate_commit_hook_active(str(repo.path)) is False          # no hook file: nothing runs the manager
    repo.write(".git/hooks/pre-commit", "#!/bin/sh\nexec pre-commit run\n")
    assert aigate.aigate_commit_hook_active(str(repo.path)) is True


def test_a_plain_commit_is_checked_in_process_when_the_hook_cannot_be_trusted(repo):
    """A hook manager config names the gate and the hook file exists, but git is pointed to another hooks folder (here through the
    repository's own config): the config proves nothing, so a commit that stages files itself is refused, not let through."""
    write_manager_config(repo)
    repo.write(".git/hooks/pre-commit", "#!/bin/sh\nexec pre-commit run\n")
    repo.write("a.py", BREAKPOINT)
    command = "git add a.py && git commit -m x"
    assert hook_in_repo(repo, command).returncode == 0
    empty = repo.path.parent / (repo.path.name + "-hooks")
    empty.mkdir()
    repo.git("config", "core.hooksPath", str(empty))
    proc = hook_in_repo(repo, command)
    assert proc.returncode == 2 and "refused (split-commit)" in proc.err, proc.err
    assert aigate.aigate_commit_hook_active(str(repo.path)) is False


def test_the_gates_own_hook_in_another_hooks_folder_is_not_trusted_either(repo, tmp_path):
    proc = repo.run("install", env=person_env(repo))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert aigate.aigate_commit_hook_active(str(repo.path)) is True
    global_cfg = tmp_path / "global.cfg"
    other = tmp_path / "other-hooks"
    other.mkdir()
    global_cfg.write_text("[core]\n\thooksPath = " + str(other).replace("\\", "/") + "\n", encoding="utf-8", newline="\n")
    repo.write("a.py", BREAKPOINT)
    repo.add()
    env = {**clean_env(repo), "GIT_CONFIG_GLOBAL": str(global_cfg), "GIT_CONFIG_NOSYSTEM": "1"}
    got = run_hook(shell(repo.path, "git add a.py && git commit -m x"), repo.path, env=env)
    assert got.returncode == 2 and "refused (split-commit)" in got.err, got.err
    plain = run_hook(shell(repo.path, "git commit -m x"), repo.path, env=env)
    assert plain.returncode == 2 and "FIX code.debug_leftover" in plain.err, plain.err


# ------------------------------------------------------------------------------------------------ D: size across the nested levels

def big_encoded(parts):
    return "powershell -ec " + enc("git zz1;\n" * 1 + "".join(f"git zz{i};" for i in range(parts)) + "git commit -n -m x")


def test_nested_text_counts_towards_the_cap(tmp_path):
    for command in (big_encoded(6000), "sh -c '" + "git status; " * 2500 + "git commit -n -m x'",
                    "; ".join(["sh -c 'git status; git status'"] * 1100) + "; git commit -m x"):
        code, text = decide(shell(tmp_path, command, "PowerShell" if command.startswith("powershell") else "Bash"))
        assert code == 2 and "refused (too-complex)" in text, (command[:60], text[:200])
    assert len(text) < 1000


def test_nested_text_over_the_cap_without_a_word_that_matters_passes(tmp_path):
    assert decide(shell(tmp_path, "sh -c '" + "ls; " * 2500 + "ls'")) == (0, "")


@pytest.mark.serial        # asserts wall-clock time
def test_the_reviewers_6000_part_encoded_payload_is_decided_in_seconds(tmp_path):
    t0 = time.perf_counter()
    got = decide(shell(tmp_path, big_encoded(6000), "PowerShell"))
    assert got[0] == 2 and time.perf_counter() - t0 < 10, (got, time.perf_counter() - t0)
    t0 = time.perf_counter()
    proc = run_hook(shell(tmp_path, big_encoded(6000), "PowerShell"), tmp_path)
    assert proc.returncode == 2 and time.perf_counter() - t0 < 10


@pytest.mark.serial        # asserts wall-clock time
def test_just_under_the_cap_is_decided_in_seconds_too(tmp_path):
    t0 = time.perf_counter()
    command = "; ".join(f"sh -c 'git zz{i}'" for i in range(900)) + "; git commit -n -m x"
    got = decide(shell(tmp_path, command))
    assert got[0] == 2 and time.perf_counter() - t0 < 10, (got[1][:100], time.perf_counter() - t0)


def test_aliases_are_looked_up_once_however_many_unknown_subcommands_there_are(repo, monkeypatch):
    repo.git("config", "alias.zz7", "commit")
    calls = []
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(list(a[0])) or real(*a, **k))
    counts = []
    for n in (20, 300):
        del calls[:]
        command = "; ".join(f"git zz{i} -m x" for i in range(n)) + "; git status"
        assert aigate.agent_hook_run(raw_of(shell(repo.path, command)))[0] in (0, 2)
        git_calls = [c for c in calls if c and c[0] == "git"]
        assert len([c for c in git_calls if c[1] == "config"]) == 1, git_calls[:5]
        counts.append(len(git_calls))
    assert counts[0] == counts[1] <= 6, counts


def test_an_alias_is_still_followed_after_the_one_lookup(repo):
    repo.git("config", "alias.ci", "commit")
    repo.git("config", "alias.Loud", "commit --no-verify")
    assert hook_in_repo(repo, "git ci -n -m x").returncode == 2
    assert "refused (bypass-flag)" in hook_in_repo(repo, "git loud -m x").err
    assert hook_in_repo(repo, "git status").returncode == 0
