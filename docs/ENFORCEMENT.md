# Enforcement layers

No single layer stops a determined person or agent. Use them together; each one covers what the one before it cannot.

| Layer | Stops | Cannot see |
|---|---|---|
| `pre-commit` and `pre-push` hooks (`aigate-lite install`) | a bad change at the moment of `git commit` or `git push` | `--no-verify`, a changed `core.hooksPath`, a clone without the hooks |
| `commit-msg` trailer | nothing by itself; marks a commit that passed, so a commit that skipped the hooks stands out | a trailer typed by hand |
| Agent hook (`aigate-lite agent-setup claude-code`) | an AI agent running `--no-verify`, `core.hooksPath`, plumbing commits, or editing `.git/`, `.aigate/` and Claude's settings files, before the command runs; checks a plain `git commit` first | variables, shell functions and scripts it cannot read, `git rebase` and the cherry-pick or revert of an ordinary commit (no pre-commit hook runs for them; pre-push and `ci` catch them), tools other than Bash, PowerShell, Write and Edit, variables that hold a command, PowerShell expressions, a commit made in another clone and brought in by `pull`, `merge` or `reset`, `export GIT_DIR=...; git commit`, a machine without the hook, a Claude Code that fails open |
| `aigate-lite ci` (see [CI.md](CI.md)) | reports a commit with no trailer or a wrong one (`gate.bypassed`, `gate.trailer_mismatch`) and checks the whole range | a trailer that matches a change that is bad in a way no rule knows |
| Branch protection and CODEOWNERS | merging without the required check, and changes to `.aigate/`, `.github/workflows/` and `.claude/` without a reviewer | nothing it is not configured for |

The agent hook is best effort and not a security boundary: it is a reader of one command line (a lexer, not a shell), not a sandbox. The guarantees come from the git hooks, pre-push, hook integrity and `ci`. It makes the easy ways round the gate fail
loudly and tells the agent what to do instead (stop and ask the person). The server-side check is the one that cannot be skipped
from a developer's machine. Details: [AI_AGENTS.md](AI_AGENTS.md), [USAGE.md](USAGE.md), [CONTRACT.md](CONTRACT.md).
