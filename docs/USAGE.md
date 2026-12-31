# Using aigate-lite

Setup modes, the hooks, task scopes, baselines, presets and the output formats. The short version is in the
[README](../README.md); every rule is in [RULES.md](RULES.md).

## Quick start

```bash
# inside your project
aigate-lite replay                                 # optional: what it would have stopped in your last 100 commits
aigate-lite setup                                  # adds both hooks, writes .aigate/lite.toml
aigate-lite audit                                  # see what is already in the repo
aigate-lite baseline                               # optional: accept today's findings so only new ones block
git add .aigate && git commit -m "add aigate-lite"
```

## Try it on your own history: `replay`

`aigate-lite replay` judges the commits you already have and lists the ones the gate would have stopped. It needs no setup and changes nothing in the
repository: no config, no hooks, no index, no work tree.

```
$ aigate-lite replay --last 20
aigate-lite 1.0.0 · replay · 4 commits · 2026-11-04 to 2026-11-16 · offline
would have stopped 2 of 4 commits (50%): 1 by a person, 1 by an AI agent

  1259aa44  2026-11-16  Do not crash without a price file
      FIX    code.swallowed_exception  app/store.py:8      `except Exception:` with an empty body
  1f0b7e91  2026-11-12  Simplify the cart
      FIX    tests.deleted             tests/test_cart.py  1 test(s) removed: test_total_with_tax

by rule:  code.swallowed_exception 1 · tests.deleted 1
not checked: 1 commit (the first commit of a history has nothing to compare it with)
package checks did not run (use --online)
These commits are already in your history, so some stops may be fine as they are.
next: aigate-lite setup
```

- `--last N` takes the newest N commits (default 100), `--range BASE..HEAD` those of a range. Merge commits are left out.
- Each commit is judged alone against its parent, as `check --range` would. Whether a person or an AI agent made it comes from the commit's author and trailers,
  never from the shell you run it in.
- Today's `.aigate/lite.toml` from the work tree counts for every commit (the defaults when there is none). The baseline and the task scope do not, and `[[commands]]` never run.
- `by rule` counts commits. The most serious commits come first: 10 of them, with 3 findings each; `-v` shows all.
- It stops after 60 seconds, once the commit it is on is done, and says how many commits were not checked. `--max-seconds S` changes that; 0 is no limit. Ctrl-C also ends with the report.
- `--online` looks packages up too. The registry and vulnerability data are those of today, so a package that was fine then may be reported now.
- `--format md` prints a block to paste into an issue, `--format json` everything ([CONTRACT.md](CONTRACT.md)).
- It exits 0 whatever it finds: it is a report, not a gate. An AI agent may run it.

## Without installing, and how `setup` picks a mode

Without installing anything: `python3 /path/to/aigate_lite.py setup` (Windows: `py C:\path\to\aigate_lite.py setup`)
copies the gate into `.aigate/`, and the commands become `python3 .aigate/aigate_lite.py <command>`
(Windows: `py .aigate/aigate_lite.py <command>`).

`setup` is `install` plus `init`; it never overwrites an existing `.aigate/lite.toml`. Run from a loose `aigate_lite.py` (as
above) it vendors the gate into `.aigate/`, because a loose file cannot be found again by name; run from an installed package
(`pipx install aigate-lite`) the hooks run the installed tool instead (`--mode installed|vendored` chooses explicitly). A
repository that already has `.aigate/aigate_lite.py` stays vendored, and `setup` says whether its copy was updated (from which
version to which) or is unchanged; a copy newer than the running tool is kept, with a warning. `aigate-lite unvendor`
switches such a repository to the installed tool. `audit` is `check --all`.

On Windows use `py -3` instead of `python3`; the installed hooks use the interpreter that ran `install` (pinned in `.git/hooks`, never committed) and, if
that is gone, look for `python3`, `python`, `python3.14`..`python3.11`, `py -3.14`..`py -3.11`, then `py -3`.

## Manual setup and what runs when

**Manual setup** (what `setup` does, step by step):

```bash
aigate-lite install                                # adds the three hooks (they run the installed aigate-lite)
aigate-lite init                                   # optional: starter .aigate/lite.toml
git add .aigate && git commit -m "add aigate-lite"
```

`aigate-lite install --vendor` instead copies the gate into `.aigate/aigate_lite.py`, so teammates need no install.

From then on:

| When | What runs | Checks |
|---|---|---|
| `git commit` | `pre-commit` hook | The staged changes |
| `git commit` (after the message is written) | `commit-msg` hook | Adds one `Aigate-Lite:` trailer line to a commit that passed the check (see below). It never blocks a commit, except when the message names an AI and the staged change then fails the agent rules. |
| `git push` | `pre-push` hook | Every commit being pushed, one by one for secrets. This catches commits made with `--no-verify`. |
| Any time | `aigate-lite check` | Staged changes, or `--range origin/main..HEAD` |
| Audit | `aigate-lite audit` (same as `check --all`) | Every tracked file in HEAD, including the root commit (not used by hooks) |

`--vendor` makes the hooks portable: they run `.aigate/aigate_lite.py` with whatever `python3` is on
the PATH, so teammates only need to run `python3 .aigate/aigate_lite.py install --vendor`
(Windows: `py .aigate/aigate_lite.py install --vendor`).
Without `--vendor`, the hooks point at the script's current location.

**Hook integrity and the vendored gate.** `setup` and `install` also record the hooks (and, vendored, approve the copy of the gate
they wrote) in a signed file in the git directory, and every commit and push checks that the hooks are still there and unchanged
(`gate.hook_missing`, `gate.hook_modified`; `aigate-lite doctor` shows the `hooks.integrity` row). After `git pull` brings a
different `.aigate/aigate_lite.py` (a teammate upgraded it), commits and pushes stop with
`the vendored gate .aigate/aigate_lite.py changed since it was approved` until a person has read the change and runs:

```bash
git diff HEAD@{1} -- .aigate/aigate_lite.py     # or whatever you review it with
aigate-lite trust --gate                        # or: python3 .aigate/aigate_lite.py trust --gate (Windows: py ...)
```

`trust --gate` adds the digest of the copy in `.aigate/` to the approval line of the vendored hooks (the last 8 are kept) and signs
the record again; it refuses when the hooks no longer match their record (run `aigate-lite setup` then). `setup --vendor` over an
older vendored copy approves the copy it wrote; a copy newer than the running tool is kept and is not approved. AI agents cannot run
`setup`, `install`, `unvendor` or `trust`. `AIGATE_SKIP=1` (a person) skips an unapproved gate without running it.

**Existing hooks.** If you already use husky or the pre-commit framework, `install` prints the line or
YAML snippet to add instead. `--force` installs anyway; your old hook is kept as `<hook>.local` and
still runs first.

### The check trailer

The `commit-msg` hook stamps a commit that passed `check --staged` with one line:

```
Aigate-Lite: 0.9.0 pass human sha256:e597db6afc9e6b3daeea9d8c8009de9b
```

The line says which check passed, who it judged the commit as and a hash of the change and of the config. `aigate-lite ci` uses it
to find commits that were never checked (`git commit --no-verify`, no hook installed): see [CI.md](CI.md). It is a signal, not proof:
a person can type the line, and the real gate is `ci` on the server. Notes:

- The hook acts only on a commit the pre-commit check passed a moment before. `--no-verify` skips both hooks, so the commit has no
  trailer; so does a commit made in a clone without the hooks.
- `git commit --amend` gets a trailer with two hashes (the change against the amended commit and against its parent) when the amended
  commit itself carried a valid trailer; a commit made with `--no-verify` and then amended gets only the first hash, so `ci` still
  reports it. To re-stamp a commit on purpose (the change is checked again): `git reset --soft HEAD^ && git commit -C HEAD@{1}`. A rebase,
  cherry-pick or revert runs no hooks and keeps the message and trailer as they were; a rebased commit whose change is the same
  still matches.
- A message that names an AI (`Co-Authored-By: Claude`, ...) makes the hook check the staged change again by the AI agent rules
  before it adds the trailer; a failing change stops the commit and prints the findings.
- `[gate] trailer = false` turns the trailer off (and `install` leaves out the `commit-msg` hook). An AI agent cannot turn it off: its
  config is read from HEAD.
- `aigate-lite doctor` reports a missing `commit-msg` hook; `aigate-lite uninstall` removes it with the others.

### Claude Code: `agent-setup`

`aigate-lite agent-setup claude-code` adds a `PreToolUse` hook to `.claude/settings.local.json` that refuses the shell commands and
file edits that would get an AI agent round the gate (`--no-verify`, `core.hooksPath`, plumbing commits, edits of `.git/`, `.aigate/`
and the Claude settings files) and checks a plain `git commit` before it runs. `--remove` takes it out again, `--list` shows the
agents that have an adapter, `--mode installed|vendored|path` picks how the hook finds aigate-lite (the default is the mode of
`install`). `aigate-lite doctor` has an `agent-hook` row, and `uninstall` reminds you to remove it. See [AI_AGENTS.md](AI_AGENTS.md)
for the list and for what it cannot see.

## Instructions for your agents: `agents-md`

`aigate-lite agents-md` prints a short block of instructions for the repository's agent file (`AGENTS.md`, or whatever `[agents] file`
names): that every commit is checked, what to run, what an agent cannot do (add allow entries, change `.aigate/`, widen the scope,
baseline findings), the paths it may not change, and the task scope when one is set. `aigate-lite agents-md --write [FILE]` inserts it
between two marker lines or replaces the block already there, leaving the rest of the file alone; a person runs it, an AI agent is
refused. Run it again after an upgrade (`aigate-lite doctor` warns when the block is out of date). See [AI_AGENTS.md](AI_AGENTS.md)
and [CONFIGURATION.md](CONFIGURATION.md) (`[agents]`).

## Declaring a task scope (scope creep)

```bash
aigate-lite scope set 'src/auth/**' 'tests/auth/**'   # before you start the AI on a task
aigate-lite scope show
aigate-lite scope clear                                # when the task is done
```

The scope is stored inside `.git/`, so it is per-clone and never committed. An AI agent cannot change it (see
[AI_AGENTS.md](AI_AGENTS.md)).

## Existing project? Accept today's findings with `baseline`

```bash
aigate-lite check --all                             # see what is already there
aigate-lite baseline                                # record non-secret findings in .aigate/baseline.json
git add .aigate/baseline.json && git commit -m "baseline"
```

Fingerprints do not depend on line numbers, so unrelated edits do not resurrect old findings. Secrets are never
baselined unless you pass `--include-secrets` (rotate them instead), and a baseline never hides *new* copies of an old finding.
The file is applied only once it is committed: until then `audit` and `check` say "baseline.json exists but is not committed, so it
is not applied yet".

**When a baseline applies**, exactly:

- `audit` (and `check --all`): the baseline committed at HEAD, every listed finding.
- `check` of staged changes (the commit hook): the copy in the index (the staged one, else the committed one). On the lines you edit, it
  accepts only as many findings as the change removed, so an edited line keeps its debt and a new copy of an old finding is reported.
- A person's `check --range` and a push to a remote that has the base (the pre-push hook): the entries present at the base (what
  the remote or the target already has) **and** at the tip, on edited lines, with the same cap. Entries that the change itself
  adds do not apply to that change, and `gate.baseline_changed` (warn) says how many it added. Without `--config`,
  `[baseline] apply_on_push` is read from the base, so a change cannot switch it off for itself. A new branch that grows from a
  commit a remote-tracking ref reaches, including an older commit of a remote branch that has since moved on, uses the baseline
  of that commit.
- No baseline at all, whatever `apply_on_push` says (the key is not read), for a person and for an AI agent, when a push has no
  baseline source:
  - a base that no remote-tracking ref knows (a local merge of two known commits, say);
  - a branch that shares history with a remote-tracking ref but whose first new commit has no parent (an unrelated history joined
    with `git merge --allow-unrelated-histories` or `git subtree add`);
  - a pre-push line whose remote sha is not zero but not known to this clone (a force push over work you never fetched, a push by
    URL): the remote is not empty.
- A person's first push of a branch whose commits share no commit with any remote-tracking ref of any remote (the remote holds
  none of the history; one ref in the push): the baseline at the tip, read as `audit` reads it. Entries for `secrets.*` are ignored,
  so a secret in the history or at the tip still blocks. The report says
  `note: N findings are accepted by .aigate/baseline.json (committed in <sha>); -v lists them`. Here there is no base, so the
  tip's `apply_on_push` is read. A repository that has never fetched its remote, or whose tracking refs are missing (pulled by URL, refs deleted), looks like this
  case: `git fetch` first if you want the base read instead.
- An AI agent: unchanged. `.aigate/` stays forbidden to it. Three things are stricter: in a range or a push with a base it reads
  the entries present at the base **and** at the tip, as a person does (a change that removes an entry cannot hide that finding
  from an agent); with `--config FILE` in CI the baseline of a range or a push is read from the base for everyone, never from the pull
  request's working tree; and when a push has no baseline source (the cases above that give a person none) an agent gets none
  either. When one push carries several refs, every ref is judged by the entries that all of them accept, for an agent too.
  (A person whose `--config` file sets `apply_on_push = false` is judged by that file's value: the tip baseline under the older
  capped rule, not the base's.)
- `[baseline] apply_on_push = false` (see [CONFIGURATION.md](CONFIGURATION.md)) gives a person the older rule on a push or range: a
  baseline accepts only as many findings as the change removed. A value that is not true or false counts as true and is reported.
  With `--config FILE` the value comes from that file, so the file must not come from the change being checked (as with the rest of
  the CI config); "read from the base" holds only when no `--config` is given.

## Fixing the mechanical findings: `fix`

```bash
aigate-lite fix                  # staged changes: a diff of what it would change (debugger lines, focused tests, env files)
aigate-lite fix --yes            # apply it and stage the edits
aigate-lite fix --all            # the same for the tracked files (what `audit` reads); the edits are staged, not committed
aigate-lite fix --all --allow-pass --yes   # a debugger line that is the only statement in its block becomes `pass`
```

`fix` never runs from a hook. A line it cannot change safely is listed with its file, line and the reason; the rest of that file
is still fixed. When it changes nothing it says why: nothing staged, findings in committed files (use `--all`), or findings that
need a manual change (with their rules). `check` and `audit` name `fix` on their `next:` line only when it can change something.

## Where the gate looks

The gate uses the git repository that contains the current folder. When that is a parent of the folder you are in it says so
("using the git repository at ..."), and `setup` and `install` stop and ask for `--yes` if the folder has no tracked files at all
(usually a new project that needs its own `git init`). A manual `check` or `audit` also says how many files in the current
folder were not tracked, because they were not scanned.

## Presets

`preset = "relaxed" | "balanced" | "strict"` in `.aigate/lite.toml` (default `balanced`); `init` picks one for you.
Your own `[rules]` settings always win (this includes turning the "core" rules of [CHECKS.md](CHECKS.md) on for people). `strict` turns
them on. The full table of what each preset changes is in
[docs/RULES.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/RULES.md) (generated by `scripts/gen_docs.py`).

## Output and exit codes

- `--format text` (default), `json` (stable schema), `github` (annotations for Actions) or `sarif`
  (SARIF 2.1.0, for code-scanning uploads).
- `--format agent` is the text for coding agents: `AIGATE protocol=1 verdict=... risk=... exit=... who=...`, one line per finding
  (`can_autofix=yes` and `ask_human=yes` where they apply), one `NEXT` line, `TOOL`, `END`; `--agent-protocol 0` prints the 0.8 layout
  (the flag is a usage error without `--format agent`).
  See [CONTRACT.md](CONTRACT.md).
- `-q` prints only what stops the commit; `-v` adds hints, fingerprints and allowed findings. A text report that prints
  a finding ends with a one-line credit (see [CREDIT.md](CREDIT.md)).
- Exit codes: `0` pass or warnings only, `1` fix or block, `2` usage, git or internal error (one line, never a traceback). `--format json` carries `schema_version`. What stays stable (exit codes, JSON keys, rule ids, versioning and deprecation) is in [docs/CONTRACT.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CONTRACT.md).
- `aigate-lite ci` is `check --range` for a CI job: it works out the range from the CI variables, judges it by the config and
  baseline of the range's base and never runs `[[commands]]`; see [CI.md](CI.md).
- The verdict is the strongest action found. A Fix verdict becomes Block when the risk score is 60 or
  higher; the score uses the same formula as the full gate.
