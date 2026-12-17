# Enforcement layers

No single layer stops a determined person or agent. Use them together; each one covers what the one before it cannot.

| Layer | Stops | Cannot see |
|---|---|---|
| `pre-commit` and `pre-push` hooks (`aigate-lite install`) | a bad change at the moment of `git commit` or `git push` | `--no-verify`, a changed `core.hooksPath`, a clone without the hooks |
| Hook integrity (recorded by `setup` and `install`) | a hook that was deleted, edited or made non-executable, and a vendored gate nobody approved: the next commit or push, from any other hook, reports it (a person: FIX; an AI agent: BLOCK) | anything that can read the signing key and so compute the signature (a program running as you, an agent that supplies a key of its own through `AIGATE_CACHE_DIR`); removing every aigate hook (then only `ci` and a required status check see it); hooks managed by husky, lefthook or the pre-commit framework |
| `commit-msg` trailer | nothing by itself; marks a commit that passed, so a commit that skipped the hooks stands out | a trailer typed by hand |
| Agent hook (`aigate-lite agent-setup claude-code`) | an AI agent running `--no-verify`, `core.hooksPath`, plumbing commits, or editing `.git/`, `.aigate/` and Claude's settings files, before the command runs; checks a plain `git commit` first | variables, shell functions and scripts it cannot read, `git rebase` and the cherry-pick or revert of an ordinary commit (no pre-commit hook runs for them; pre-push and `ci` catch them), tools other than Bash, PowerShell, Write and Edit, variables that hold a command, PowerShell expressions, a commit made in another clone and brought in by `pull`, `merge` or `reset`, `export GIT_DIR=...; git commit`, a machine without the hook, a Claude Code that fails open |
| `aigate-lite ci` (see [CI.md](CI.md)) | reports a commit with no trailer or a wrong one (`gate.bypassed`, `gate.trailer_mismatch`) and checks the whole range | a trailer that matches a change that is bad in a way no rule knows |
| Branch protection and CODEOWNERS | merging without the required check, and changes to `.aigate/`, `.github/workflows/` and `.claude/` without a reviewer | nothing it is not configured for |

The agent hook is best effort and not a security boundary: it is a reader of one command line (a lexer, not a shell), not a sandbox. The guarantees come from the git hooks, pre-push, hook integrity and `ci`. It makes the easy ways round the gate fail
loudly and tells the agent what to do instead (stop and ask the person). The server-side check is the one that cannot be skipped
from a developer's machine. Details: [AI_AGENTS.md](AI_AGENTS.md), [USAGE.md](USAGE.md), [CONTRACT.md](CONTRACT.md).

## Hook integrity: what each layer can guarantee

`aigate-lite setup`, `install`, `unvendor` and `trust --gate` (a person; an AI agent is refused) write a record of the hooks in
`<git common dir>/aigate/installed`: a small text file, outside the work tree, so a `git pull` cannot change it. It lists the
SHA-256 of each hook (line endings read as LF), whether it is executable, whether a `<hook>.local` ran before it, and, for a
vendored gate, the digest and version of every approved copy. It is signed with HMAC-SHA256 under the key of the result cache
(`results.key`, in the cache folder, created 0600 by the commands above only; an AI agent's run and `doctor` only read it).

| Situation | Person | AI agent |
|---|---|---|
| A recorded hook is gone (`gate.hook_missing`) | FIX at the next commit or push | BLOCK |
| A recorded hook was edited or lost its executable bit (`gate.hook_modified`) | FIX | BLOCK |
| The record is gone and any hook carries the tool's mark (the integrity marker may have been removed with it) | a note when the hooks carry the integrity marker, else nothing | BLOCK (`(hook record)`) |
| The signature does not verify, the key is gone, or the record cannot be read | a note; the hooks are still compared with the record | BLOCK (`(hook record)`): an agent can write the hooks and the record, so only a verified signature is evidence |
| The record names another hooks folder, or lacks a hook of ours that exists | FIX (`(hook record)`) | BLOCK |
| git ran the hooks from another folder (`core.hooksPath`, `GIT_CONFIG_COUNT`, a copy of the hooks) | FIX (`(hooks dir)`) | BLOCK |
| Hooks from before this check (no marker, no record) | nothing; `doctor` warns | BLOCK until a person runs `aigate-lite setup` (the same files could be an agent's) |
| Hooks managed by a tool (husky, lefthook, the pre-commit framework), none of ours | nothing; `doctor` says "not checked" | the same |
| The vendored gate is not one a person approved | the hook stops before the gate runs (exit 1) and says to review it, then run `aigate-lite trust --gate` | the same; an agent cannot approve, and its run needs the signed record to list the gate as well |
| The same with `AIGATE_SKIP=1` | skipped, exit 0, the unapproved script is not run | ignored: exit 1 |

What it does: every `check --staged` and `check --push` compares every recorded hook, its own included, before anything can skip
the run (`AIGATE_SKIP` does not skip a gate whose hooks changed). `aigate-lite ci`, `--range` and `--all` never read the record: a
CI runner has no hooks of yours, and `gate.bypassed` is the CI view. `aigate-lite doctor` shows the `hooks.integrity` row (it
fails for a gone or changed hook, a `core.hooksPath` that points elsewhere and an unapproved vendored gate, and warns for
hooks with no record or a bad signature). The check runs inside the hook's own Python process: nothing new is started. A vendored
gate is the one place where the check has to happen before the gate's own code, which could be the thing that was changed: the
hook's loader reads the record, checks its signature and the gate's digest in it, and for an AI agent refuses to start the gate
unless both hold.

What it guarantees: detection (for an AI agent, a block) when a hook, the record or the signing key is changed by anything that
cannot also compute the HMAC. An agent that edits a hook and rewrites the digest in the record leaves a signature that does not
verify; one that removes the record or the integrity marker is blocked as well.

What it does not: the record, the key and the hooks live in the same user account.
- Anyone who can read `results.key` can write a record that matches modified hooks. That includes a program running as you and an
  AI agent that runs `git commit` with `AIGATE_CACHE_DIR` (or `XDG_CACHE_HOME`, `HOME`) set to a folder it made, with a key of its
  own, and a record signed with it. The loader and the gate ignore a key inside the work tree or next to the vendored gate, not one
  elsewhere.
- A person's run is only told, by a note, when the signature does not verify (a cleared cache folder makes a new key and looks the
  same), so a gate that an agent laundered runs at the person's next commit with a note. Re-run `aigate-lite setup` after clearing
  the cache folder.
- Removing every aigate hook, or running git with `core.hooksPath` pointing at hooks that do not run the gate at all, leaves nothing
  local to notice: only `ci` (it reports each commit with no trailer) and a required status check, and pre-push hooks that were not
  removed. The `(hooks dir)` check reports a copy of the hooks that still runs the gate (a copy that never runs the gate is not seen).
- An AI agent's run of a vendored gate hashes the script and then starts it in a second interpreter that reads the file again: a
  program that swaps the file between the two reads (a background process of the agent) gets another script run. This hash-then-run
  race is open for agents; a person's run compiles the bytes it hashed.
- A person's run on native Linux skips the hash when size, mtime, inode and ctime of the script match the last approved run,
  trusting a stat file in the private cache folder that carries a signature under the key; there a program cannot restore a ctime,
  and one without the key cannot write a stat file that verifies. The shortcut is not used on Windows, macOS or WSL (a Windows
  program can set the change time of a file under `/mnt` back, and macOS is untested): there the script is hashed on every run,
  which took 3.5 ms for the 864,761-byte gate (3.47 ms on Windows, 3.35 ms on WSL; read, CRLF replace and SHA-256 in one process).
- The hook knows an agent that only the config declares (`[provenance] agent_env`) as it was when `setup` wrote the hooks; one added
  later is stopped by the gate itself (BLOCK) but its hook run starts Python without `-I` until `setup` is run again.
- Hooks in `.git/hooks` are for the repository's own hooks folder; a hook manager's folder is not checked.

That is the limit of any local check; server-side `ci` and branch protection are the layers that do not depend on the machine. The
commands that write the record or approve a gate refuse to run for an AI agent (`setup`, `install`, `unvendor`, `trust --gate`,
`trust`); an agent-written copy of the tool that dropped the refusal would need a signing key to write a record that verifies: the
real one is out of its reach, but an agent that supplies its own cache folder (`AIGATE_CACHE_DIR`) signs with its own key, as the
bullets above say, and its own commit then passes. The agent hook, `scope.forbidden_path` on `.aigate/**` and `ci` (which reads the
config of the base branch) refuse or report that first.
