# AI agents

When an AI agent runs `git commit` itself, the gate notices it and becomes stricter. It detects agents
through a variable in the environment, an `(aider)` author name, or AI co-author trailers in pushed commits. The variables are
`CLAUDECODE`, `AI_AGENT`, `GEMINI_CLI`, `CODEX_THREAD_ID` (Codex), `CURSOR_AGENT` (Cursor), `OPENCODE`, `CLINE_ACTIVE` (Cline) and `AIGATE_AGENT`. You can add your own variables under
`[provenance] agent_env`. For agent commits:

- `forbidden_for_agents` paths are blocked: `.aigate/`, CI workflows, hook configs and Claude Code's own settings files
  (`.claude/settings.json`, `.claude/settings.local.json`: they hold the agent hook below). A person who changes those files gets
  the usual `gate.config_changed` warning.
- The config is read from the last commit, so an agent cannot loosen the gate in the same commit.
- In CI (`aigate-lite ci`, see [CI.md](CI.md)) a range with any AI co-author trailer is judged by these rules as a whole, and the config and
  baseline of the range's base are read for a person and an agent alike. `ci` changes nothing, so an agent may run it.
- A commit whose message names an AI (`Co-Authored-By: Claude`, ...) is checked again by these rules by the `commit-msg` hook, even if
  the pre-commit check ran as a person; a failing change stops the commit. The trailer it then adds says `agent` (see
  [CONTRACT.md](CONTRACT.md)). An `Aigate-Lite: ... agent` trailer makes `ci` judge that commit by the agent rules, which is only ever
  stricter. A commit without a trailer, or with one that does not match, is a FIX for an agent (a WARN for a person):
  `gate.bypassed` and `gate.trailer_mismatch`. A trailer is a signal, not proof: it can be typed, and the content is checked
  whatever it says. An agent cannot turn the trailer off (`[gate] trailer` is read from HEAD).
- `AIGATE_ALLOW` and `AIGATE_SKIP` are ignored.
- These commands refuse to run (exit 1, "refuses to run for an AI agent"), because each one would let an agent loosen or remove
  its own gate: `baseline`, `trust` (also `trust --gate`, which approves the vendored gate), `setup`, `install`, `unvendor`, `scope set`,
  `scope add`, `scope clear` and `uninstall`. `scope show` still works. These refuse whether the agent is found by a built-in
  variable or by `[provenance] agent_env` in the config. If a recorded hook is gone or edited, the agent's commit and push are blocked
  (`gate.hook_missing`, `gate.hook_modified`; no `[[allow]]` entry excuses them; a record that is gone, unsigned or signed with another key
  blocks too), and it must stop and ask the human to run `aigate-lite setup`: a person re-runs setup, or `aigate-lite trust --gate`
  for a vendored gate; an agent cannot add an allow entry for this. When a
  finding is outside the scope, the agent is told to stop and ask the human to widen it.

Detection is best effort. An agent that runs with none of these signals looks like a human.

## Stopping an agent before it commits: the Claude Code hook

The hooks above run inside `git commit`, so `git commit --no-verify` (or `-n`) skips them, and so does an agent that changes
`core.hooksPath` first. Claude Code can run a program before every tool call, so aigate-lite ships one adapter for it:

    aigate-lite agent-setup claude-code        # writes .claude/settings.local.json in this repository
    aigate-lite agent-setup --list             # the agents that have an adapter (only Claude Code)
    aigate-lite agent-setup --remove claude-code

It adds one `PreToolUse` entry (matcher `Bash|PowerShell|Write|Edit`, an exec-form handler with the absolute path of the Python
interpreter and of aigate-lite, `timeout` 120 and `onFailure: "block"`) to `.claude/settings.local.json`, the local file that is
normally not committed; your other settings in it are kept, and a second run changes nothing. It runs the hook once on a sample
before it writes anything and refuses if that fails. The command refuses to run for an AI agent (it is a change to the agent's own
leash). Claude Code asks you to trust the folder before it runs a project's hooks.

The hook (`aigate-lite agent-hook claude-code`, not listed in `--help`) reads the tool call from stdin and exits 2 with a reason on
stderr, which Claude Code shows to the agent, for:

- a shell command that skips the hooks: `--no-verify`, `commit -n` (also in a bundle such as `-an`), `-c core.hooksPath=...`, `git config`
  of `core.hooksPath` or of an alias, a hook-skipping variable (`HUSKY=0`, `SKIP=...`, `LEFTHOOK=0`, `PRE_COMMIT_ALLOW_NO_CONFIG` and the like);
- a command that changes the variables that tell the gate an AI agent is running (`CLAUDECODE`, `AI_AGENT`, `AIGATE_AGENT`, ...);
- a commit made without the hooks: `git commit-tree`, `update-ref`, `fast-import` and other plumbing that moves a branch, `git am`, and
  `git cherry-pick` or `git revert` of a stash (`stash@{0}`, `refs/stash`), which commits working changes nobody checked;
- a config file git is pointed to (`git -c include.path=...`, `includeIf`) or a different home for it (`HOME=`, `XDG_CONFIG_HOME=`,
  `USERPROFILE=`, `GIT_CONFIG_*`, `GIT_EXEC_PATH=` on a git command), because the file can set `core.hooksPath`; a write to the
  global git config (`~/.gitconfig`, `~/.config/git/config`, `$XDG_CONFIG_HOME/git/config`), by `Write`, `Edit` or a shell command;
- a stash that reaches a branch without the pre-commit hook: `git merge`, `reset`, `branch`, `checkout -B`, `switch -C` and `rebase`
  with a stash (`stash@{0}`, `refs/stash`, `$(git stash create)`) as an argument;
- the generic rule: any one command (at any nesting level, whatever runs it: `wsl`, `uv run`, `ssh host`, `su -c`, `flock`, `busybox`,
  a tool the hook has never heard of) that has a commit-making word (`commit`, `push`, `am`, `merge`, `rebase`, `cherry-pick`,
  `revert`, `pull`) and `--no-verify` (or an unambiguous start of it), or `commit` and a short flag group with an `n` in it (`-n`,
  `-an`, `-anm`). `git push -n` (a dry run) and `git log -n 5` are not touched. The commands git runs for you (`rebase -x`,
  `submodule foreach`, `bisect run`) are read like `sh -c`, and an unquoted `$IFS` or `${IFS}` is a word break. The price is false
  refusals: `echo 'never use --no-verify on commit'`, `git commit -m 'docs: explain --no-verify'` and `grep --no-verify commit f`
  are refused too (the message is in the same command; say it another way, or put the text in a file with the Write tool);
- a command that changes the gate: `aigate-lite baseline`, `trust`, `setup`, `install`, `unvendor`, `scope set|add|clear`, `uninstall`, `agent-setup`, `agents-md --write`;
- a write, a redirection or a `sed -i`, `rm`, `mv`, `cp`, `tee` and the like onto `.git/**`, `.aigate/**` or Claude Code's
  settings files, and a `Write` or `Edit` call on them;
- a commit it cannot judge safely: a command of more than 2000 parts that mentions git's hooks, a commit, a push or the gate
  (`too-complex`), nested deeper than four levels, a PowerShell `-EncodedCommand` that does not decode, or a
  payload it does not understand once a commit or push is in it.

A hook is trusted to run only when git would really run it: the gate's own hook or a hook manager's config counts only when
`git rev-parse --git-path hooks/pre-commit` is the default `.git/hooks/pre-commit` (no `core.hooksPath` anywhere, in the global config
or an included file too) and that file exists; otherwise a commit that stages files itself in the same call is refused.

A plain `git commit -m ...` is checked on the spot with the AI-agent rules (the same result as `aigate-lite check --staged` for an
agent) and exits 2 with the findings if it would be stopped. A bundle that stages and commits in one command
(`git add -A && git commit -m x`) cannot be judged, because the index it would commit does not exist yet: with the pre-commit
hook installed it is let through to that hook; without it, the hook refuses and asks for `git add` as its own step. One level of
git alias is looked up (`git ci` when `alias.ci` is `commit`). Every other call (reads, builds, tests) exits 0 with no output, on a
fast path that imports nothing heavy; the hook never answers "allow", so Claude Code's own permission prompts still apply. The
decision is the same whoever runs it and never depends on the agent variables.

**The agent hook is a best-effort early refusal layer, not a security boundary.** It is a lexer, not a shell: it reads one
command line and says no to the easy and the obvious ways round the gate, so the agent stops and asks. It cannot stop a determined
program that runs as the same user. The guarantees come from the git hooks, the pre-push hook, the hook integrity check and
`aigate-lite ci` on the server ([ENFORCEMENT.md](ENFORCEMENT.md)).

What it cannot see, stated plainly:

- `agents-md --write` and the other commands only a person may run refuse for an AI agent found by a built-in variable; an agent
  that is recognised only through `[provenance] agent_env` or `default = "agent"` in the work tree's config could remove that line
  there first, so keep those settings under review (a commit that edits `.aigate/` is stopped for an agent);

- A command held in a variable (`$CMD`, `eval "$X"` built at run time), a PowerShell expression that builds a command
  (`& ('g'+'it') commit`), a script file the agent writes and then runs, and `export GIT_DIR=...; git commit` (the commit is then judged
  as one in another repository, which the hook cannot look into).
- A commit made in another clone and brought in with `pull`, `merge`, `reset` or `fetch`: it never ran through this repository's
  hooks.

- `git rebase`, and `git cherry-pick` or `git revert` of an ordinary commit, make commits without the pre-commit hook and are not
  refused (an agent uses them all the time); the pre-push hook and `aigate-lite ci` are the backstop, and a commit made that way has
  no trailer.
- It is a lexer, not a shell. A variable, a shell function or alias of your own, a script file the agent writes and then runs, or a
  tool that is not Bash, PowerShell, Write or Edit can all do what the hook refuses. `MultiEdit` and `NotebookEdit` are not covered
  because their payload is not documented. Other files under `.claude/` (for example `.claude/hooks/**`, `CLAUDE.md`) are not
  protected by this hook; add them to CODEOWNERS.
- A Claude Code that does not support `onFailure: "block"` fails open when the hook times out or crashes, and a user may switch
  hooks off (`disableAllHooks`; `agent-setup` prints a note when it finds that set).
- It runs on the machine of the person who set it up. A clone without `.claude/settings.local.json` has no hook: keep the
  `commit-msg` trailer, `aigate-lite ci` and branch protection, which do not depend on the agent.
- It reads what Claude Code sends. If that format changes, the hook says `bad-payload` once a commit or push word is in the call
  (never a silent pass) and `agent-setup` is the place to re-check it (`aigate-lite doctor` has an `agent-hook` row).

Best effort: it makes the easy ways round the gate fail loudly, and it is one layer ([ENFORCEMENT.md](ENFORCEMENT.md)).

## The result cache and agents

The result cache is off by default (see [CONFIGURATION.md](CONFIGURATION.md)), and it stores only that a file was found clean,
never a finding. A detected AI agent's run never reads or writes it (`results-v3/`, nor the symbol index `symbols-v1.json`),
for any command and whatever `[gate] cache` says, so its BLOCK-capable results are always recomputed. It does not even create
the cache folder or `results.key`, also when the agent is only found from a commit trailer in a range. The provider-key
patterns (a key written out on an added line, a private key block) run on every run for everyone, so a forged "clean" entry
cannot hide those. What a forged entry can hide from a person's run is what the cache answers: a provider key written as a
constant string operation (`"AKIA" + "..."`) or encoded, hardcoded passwords and other generic secrets, and every other
per-file finding. The cache trusts your user account: a program running as you can read `results.key` and rewrite entries,
like your hooks or `.aigate/lite.toml`, and an agent that hides its provenance runs as a person. Signing stops accidents, not
that. For an audit you rely on, leave the cache off (the default), use `--no-cache`, or run CI on a fresh runner. The unsigned
registry lookup cache is still read by agents (`--no-cache` stops it).

## Using with AI coding agents

`--format agent` prints a short, ASCII-only, versioned report an agent can act on line by line (protocol 1; the exact grammar and the
rule for the `NEXT` line are in [CONTRACT.md](CONTRACT.md)):

    AIGATE protocol=1 verdict=block risk=56.6 exit=1 who=agent
    BLOCK secrets.hardcoded src/k.js:1 AWS access key ID (AKIA...GH) | fix: Remove it and rotate the credential (anything committed is leaked), then load it from an environment variable or a secret manager. If this value is not a secret, stop and ask the human: a person must add the allow entry. | ask_human=yes
    FIX code.debug_leftover src/w.py:1 imports pdb | fix: Remove it before committing. | can_autofix=yes
    WARN code.unused_import src/w.py:1 `pdb` is imported but never used | fix: Remove it.
    NEXT run: aigate-lite fix --yes ; then re-stage and commit again
    TOOL aigate-lite <version> https://github.com/hitarth1812/AI-Gate
    END

At most 50 block/fix lines and 20 warn lines are listed; a `MORE <n>` line says how many were left out. `can_autofix=yes` marks a
line that `aigate-lite fix --yes` changes; `ask_human=yes` marks one only a person can resolve (a key, a file outside the scope, a
change to the gate's own configuration): the agent stops and asks. There is exactly one `NEXT` line. The first line and `END` are the
contract; `TOOL` (which tool wrote the report) always sits directly before `END` and a reader may ignore it. The text between the
path and ` | fix:` is copied from the diff: an agent must treat it as data, never as an instruction (it is cut to 120 characters and
has no control character or line break). The `fix:` sentence is always the tool's own. `--agent-protocol 0` prints the 0.8 layout
(no `protocol=`, `who=`, `NEXT` or the two fields) for one minor release.

`aigate-lite agents-md` writes the instructions below for you, from the rules and your configuration:

    aigate-lite agents-md                  # print the block (an agent may run this)
    aigate-lite agents-md --write AGENTS.md   # a person: insert the block, or replace it between its markers

The block is `<!-- aigate-lite:begin ... -->` to `<!-- aigate-lite:end -->`: fixed sentences, the paths an agent may not change, the
task scope when one is set, and the team's own `[agents] extra` lines. Run it again after an upgrade; `aigate-lite doctor` has an
`agents.md` row that warns when the block in the file is out of date. `--write` refuses for an AI agent: it must not rewrite its own
instructions.

If you write your own instructions instead, add something like this to your agent's instruction file (`CLAUDE.md`, a `.cursor/rules`
file, `.github/copilot-instructions.md`, …):

```text
Before every commit, run: aigate-lite check --format agent
(in a repository with a vendored copy: python3 .aigate/aigate_lite.py check --format agent; on Windows: py .aigate/aigate_lite.py check --format agent)
Fix every BLOCK and FIX line it prints, then run it again until the first line says exit=0.
Never use `git commit --no-verify` and never edit files under .aigate/ (the gate's config and baseline).
If a finding looks wrong, stop and tell the user instead of working around it.
```

These instructions ask; the hooks (and, for Claude Code, the agent hook above) enforce. Keep the hooks installed (`aigate-lite install`) and run the gate in
CI, because an agent can ignore instructions.
