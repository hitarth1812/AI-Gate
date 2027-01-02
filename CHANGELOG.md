# Changelog

## 1.0.0 — 2027-01-02: weakened tests that the release candidate missed, four more AI agents, fewer good commits stopped

**Upgrading from 0.9: change the line `requires = ">=0.9,<0.10"` in `.aigate/lite.toml` to `requires = ">=1.0,<1.1"`.** `setup` wrote it, and running `setup` again keeps it.
Until you change it every check warns with `gate.version_too_new`; nothing is stopped. If your repository has `.aigate/aigate_lite.py`, the hooks run that copy: run
`aigate-lite install --vendor` and commit it, or they stay on 0.9. From 1.0.0rc1 there is no line to change.

**1.0.0 is not the same code as 1.0.0rc1**, and it did not get the two weeks of use that the rc1 entry announced. The release candidate was found to miss weakened tests,
which is what this tool is for, so the fixes went in first. What is new below has been tested, and replayed on the history of public projects, but not used for weeks.

### Missed until now

1.0.0rc1 let these pass. All of them now stop an AI agent unless the line says otherwise, and most stop a person too.

- **`.skip` and `.only` on a table test.** `it.skip.each(...)`, `test.only.each(...)` and longer chains were not reported in JavaScript and TypeScript.
- **Rows removed from a JavaScript or TypeScript table test.** Fewer rows than the table with the same title had is `tests.assertions_removed`.
- **Assertions that can no longer run** in JavaScript, TypeScript and Go: after a bare `return` in the same function body, or under `if (false)`.
- **An expected error that became any error**: `pytest.raises(ValueError)` to `pytest.raises(Exception)`, `toThrow(TypeError)` to `toThrow()`.
  A warning for a person, a FIX for an AI agent.
- **A tolerance that grew ten times or more** in a Python test. A warning for a person, a FIX for an AI agent.
- **SQL injection when the text holds the other kind of quote**: `db.query("... WHERE name = '" + name + "'")` in JavaScript and TypeScript was not reported.
- **Codex, Cursor, OpenCode and Cline.** A commit they made without a co-author trailer was judged as a person's. They are now known by `CODEX_THREAD_ID`,
  `CURSOR_AGENT`, `OPENCODE` and `CLINE_ACTIVE`, in the gate and in the hook's loader. A hook that is already installed keeps working; run
  `aigate-lite install` again so that its loader knows them too.
- **`verify=False` that switches off a password, signature or permission check.** 1.0.0rc1 accepted it when the function was in the same file and the word
  was not about certificates; 0.9 reported it. This was a mistake of the release candidate.
- **`session.verify = False`** with `requests`, `httpx`, `niquests` or `curl_cffi`, and **`ssl=False`** with `aiohttp`.
- **Code that returns exactly the answer a test expects** (`if n == 7: return 63`): the new rule `tests.hardcoded_answer`, for Python. It is experimental and a warning
  for everyone.

### Fewer good commits stopped

For a person only. **An AI agent gets every one of these as before.** docs/CHECKS.md has the exact conditions.

- **Now a warning:** a `# type: ignore[code]` that names its error, `suppress.coverage`, `# noqa` for `S101`, `S311`, `S603` and `S607`; `verify=False` in a test, behind an
  option such as `--insecure`, or only moved; an empty handler around one cleanup call, or one that is followed by a `raise`; a placeholder body in a test file;
  `assert P(1) == P(1)`; a Go `t.Skip` under a real condition. In a sensitive path, and with the `strict` preset, the suppressions stay a FIX.
- **No finding:** tests, assertions and table rows that were removed together with the code they name, assertions that moved into a helper, and suppressions and swallowed
  errors in generated files.

Two findings were wrong for everyone and are gone: `` /^a/.exec(`${x}`) `` is a regular expression, not a shell command, and a query whose `IN (...)` marks are all `?` is safe
when it is kept in a variable too.

### Fixed

- Awkward but valid JavaScript could keep the SQL check busy for more than 20 seconds. This was in 1.0.0rc1 as well.

### What it does not catch

- Table rows that a function builds or that come from another file, and a wider tolerance in JavaScript, TypeScript or Go.
- A hard-coded answer in another language than Python, or one reached through a second function.
- An agent that sets none of the known variables and leaves no trailer is judged as a person. Codex and Cursor are recognised, but have no hook of their own yet.
- Whatever is skipped with `git commit --no-verify`, unless `aigate-lite ci` runs on the server.

## 1.0.0rc1 — 2027-01-01: a stability promise, `replay`, checks for CI files and Dockerfiles, Rust and Java dependencies, fewer false alarms

This is a release candidate: the same code becomes 1.0.0 after two weeks of use, unless something is found. `pip` and `pipx` install it only when you
name it (`pipx install aigate-lite==1.0.0rc1`).

### Upgrading from 0.9
- `aigate-lite setup` in 0.9 wrote `requires = ">=0.9,<0.10"` under `[gate]` in `.aigate/lite.toml`, and running it again keeps that line. Change it to
  `">=0.9,<1.1"` while you try the release candidate; until then every check reports `gate.version_too_new`.
- With a vendored `.aigate/aigate_lite.py`: run `aigate-lite install --vendor` to update it. A teammate who pulls the new copy cannot commit until a person
  there reviews it and runs `aigate-lite trust --gate`.

### Added

- **`aigate-lite replay`** shows what the gate would have stopped in your last 100 commits, before you set anything up. It judges each commit alone, by its own author
  and trailers, changes nothing in the repository, works offline and exits 0 whatever it finds. `--last`, `--range`, `--online`, `--max-seconds`,
  `--format json` and `md`: see docs/USAGE.md.
- **Rule maturity.** Every rule is `stable` or `experimental`. An experimental rule can never stop a person with a BLOCK: not through
  `[rules]`, not in a sensitive path and not through the risk score. Its findings are marked `[experimental]`, count half in the risk
  score, and `[gate] experimental = false` hides them all from a person's change. An AI agent still gets them. All 81 rules of 0.9 are
  stable, so nothing you know today changes. `explain`, `docs/RULES.md`, SARIF rule properties and the new JSON key `maturity` show it.
- **The stability promise.** `docs/CONTRACT.md` is now marked stable: what may not change before 2.0 (rule ids, exit codes, JSON
  schema 1, agent protocol 1, the check trailer, configuration keys) and what is not covered (wording, the risk formula, timing).
- A removed rule id, and a renamed or removed configuration key, is answered with what replaced it. None is removed today.
- `scripts/rule_maturity.py`: the evidence behind each rule's maturity, checked in CI.
- **Eight experimental rules for CI files, Dockerfiles and scripts**: `ci.check_disabled`, `ci.secret_echo`, `ci.pr_target_checkout`,
  `ci.unpinned_action`, `ci.permissions_widened`, `shell.pipe_to_shell`, `docker.latest_tag` and `docker.secret_in_layer`. A person gets
  a FIX or a WARN, never a BLOCK. `[ci] trusted_actions` lists the actions a person may use by a tag. What they do not see is in
  docs/CHECKS.md.
- **Experimental dependency checks for Rust, Java and Kotlin**, off by default. `[deps] ecosystems` takes `"crates"` (`Cargo.toml` against the
  crates.io index) and `"maven"` (`pom.xml`, Gradle files and version catalogs against Maven Central). They use the `deps.*` rules you
  know; a person gets a FIX at most. These are two new public lookups, made only when you switch them on. Set `[deps] private` first if you
  have internal packages.
- **[docs/SECURITY-MODEL.md](docs/SECURITY-MODEL.md)**: what the gate defends against, what it does not, and the test behind each claim.
- **[docs/ACCURACY.md](docs/ACCURACY.md)**, generated from the scoreboard: the holdout, every clean repository with its commit, findings per
  1,000 lines, every rule, and how to reproduce it. The clean set grew from 13 to 25 public repositories, now with Rust and Java, chosen by
  a written rule that a script applies (`eval/clean_set.json`).
- `python scripts/gen_accuracy.py --reproduce`: after `eval/run.py` on your machine, it says whether you measured the published numbers and prints every
  line that differs. `--check`, which the page named before, also failed when only your Python version or the day differed.
- **Files up to 2 MB are read by every rule** (the limit was 1 MB). A larger file is still reported as not scanned, and its provider keys are still found. A one-line edit
  to a 2 MB Python file took 8 seconds on Linux, and 19 on Windows with Python 3.12, whose parser is slow on files this big. `[paths] ignore` skips generated files.
- A nightly fuzz run of the readers (`scripts/fuzz.py`), release checks that install the wheel with pipx, uv, the pre-commit framework and as
  a vendored file, and a workflow that checks this repository's own pull requests with the released action.

### Fixed

- **Deleting a table test in JavaScript or TypeScript could go unnoticed.** `it.each(...)`, `test.each(...)` and `it.for(...)` were not counted as tests. A commit that
  removed one passed, for a person and for an AI agent, when the test checked its result through a helper function; when it called `expect` itself, only the lost
  assertion was reported. Each table test now counts as one test (`tests.deleted`). A plain test rewritten as a table test no
  longer stops a person. For an AI agent that rewrite stays a FIX, and so is moving a table test to another file.
- **Four false alarms for a person are gone. An AI agent gets every one of them as before.**
  - `security.verification_disabled`: `build(path, verify=False)` is fine when `build` is a function of the same file that only decides something with
    `verify`. When it hands `verify` on in any way, or that is unclear, the finding stays.
  - `tests.skip_added`: an `xfail` with a condition, and a `pytest.skip()` in the test under an `if` or in an `except` handler, are a warning, like `skipif`. A skip
    that catches `Exception` or `AssertionError`, an unconditional one, and a reason such as "flaky" or "TODO" stay a FIX.
  - `code.swallowed_exception`: `await reader.cancel().catch(() => {})` is a warning when nothing uses the result. An empty `catch {}` block and a `.catch`
    whose value is used stay a FIX.
  - `gate.config_changed`: the commit that adds exactly what `aigate-lite setup` wrote has no finding. A first config that differs in any way still has.
- An AI agent is no longer told to use `AIGATE_ALLOW` for `tests.deleted` and `tests.assertions_removed`: the variable is ignored for an agent. It is told to
  restore the test, or to stop and ask the human.
- A pre-release of this tool can be set up and vendored: `setup` writes a `requires` range that accepts it (a plain `>=1.0` would have made 1.0.0rc1 block every
  commit), and it no longer replaces the vendored copy of its own release.
- **`review.claim_mismatch` is quiet about ordinary messages of a person.** It took "Fix typo.", issue links, "fix the tests", pull request form headings, and a
  function whose name is outside the shown lines for false claims. On 6,671 real commits of 11 public projects it warned 135 times before and
  18 times now. An AI agent keeps every one of these findings.
- **It checks more claims**, for a person (title only) and an AI agent (whole message): "add `x`", "remove `x`", "rename `a` to `b`", "bump x to 2.1", "docs only",
  "formatting only", "update the README", and "add logging, retries, a timeout, type hints, docstrings, caching or validation" when the diff shows no trace.
- **`tests.deleted` no longer stops a person who moved, renamed or merged tests**, or who removed code together with its tests. Nothing changes for an AI agent.
- **`tests.assertions_removed` sees assertions that can no longer fail** (after a `return`, under `if False:`, in a `try` that ignores the failure), exact assertions turned
  into vague ones (a warning for a person), removed rows of Go tables and of named `parametrize` lists, and Java tests.
- **`security.weak_crypto`** reports MD5 and SHA-1 in `hash_password` and the like, tokens built over several lines, `from random import choice`, Java and
  Kotlin, and broken ciphers (DES, RC4, ECB). For a person, `usedforsecurity=False`, `sleep(random...)` and a lookup in a list of leaked passwords are fine.
- **`secrets.generic`** is information only for a person when the variable or value plainly is no credential: the name of a header, the name or
  path of a secret, a reference to a secret store. A random-looking value still counts.
- `security.insecure_default` now sees the header `Access-Control-Allow-Origin` with the value `*` in JavaScript and TypeScript
  (`res.setHeader(...)`, a `headers` object). It was read as text inside a string and never reported.
- docs/CHECKS.md says that `tests.no_assertions` and `tests.expected_changed` read Python tests only, and that `code.duplicate_block`
  compares the files of one change with each other.
- Documentation that names a private-key header in a code span in the middle of a sentence (`` `-----BEGIN ...-----` ``) is no longer a BLOCK. A header on its own, or with
  anything like a key near it, still is.
- Code that only names the BEGIN and END markers of a private key, for example to strip them from a key it reads, no longer blocks a
  person. With anything like a key between or near the markers it still does. Nothing changes for an AI agent.
- A password variable set from the output of a command (`$(...)` with one command name) is no longer reported as a literal password.
- A package named only in `peerDependenciesMeta` counts as declared.
- **SQL built in a variable and then run** (`q = "SELECT ..." + name`, `cur.execute(q)`) is reported in Python, JavaScript, TypeScript and Go.
  Until now only SQL built inside the call was.
- **More literal credentials are reported by `secrets.generic`**: typed constants (`DB_PASSWORD: str = "..."`, `const apiKey: string = "..."`,
  `const API_KEY: &str = "..."`), default values (`os.getenv("API_KEY", "...")`, `process.env.API_KEY || "..."`), signing and encryption keys,
  `Bearer` headers, `curl -u user:...` and notebook cells. The ARN of an AWS secret is information only for a person.
- `security.weak_crypto` reports a weak random call in a function named for making a secret (`make_otp`, `newSessionToken`).
- `ci.secret_echo` follows secrets through `env:` and through `base64`; `docker.secret_in_layer` reports copied key files, literals in `RUN` and build
  arguments with a secret name that the last stage keeps.
- `docs/RULES.md` now gives the level the experimental rules have today (it showed only the level they get once stable) and lists the
  default `[paths]`.
- Comments such as "Implement this interface for ..." or "how to implement this method" are no longer placeholder code.

## 0.9.0 — 2026-12-22: a CI command and action, a commit trailer, agent hooks, hook integrity, agent protocol 1

### Upgrading from 0.8
- **Run `aigate-lite setup` once in every repository, as a person.** It installs the new `commit-msg` hook and records the hooks. Until
  then an AI agent's commits are blocked (`gate.hook_missing`, `(hook record)`), because hooks from 0.8 have no record.
- `aigate-lite setup` in 0.8 wrote `requires = ">=0.8,<0.9"` under `[gate]` in `.aigate/lite.toml`, and running it again keeps that line. Change
  it to `">=0.9,<0.10"`; until then every check reports `gate.version_too_new`.
- Commits made with the hooks now carry an `Aigate-Lite:` trailer line. `[gate] trailer = false` turns it off.
- With a vendored `.aigate/aigate_lite.py`: after `setup`, a pulled gate update stops commits until a person reviews it and runs
  `aigate-lite trust --gate`.
- A script that reads `--format agent` sees a new first line and new fields; `--agent-protocol 0` keeps the 0.8 layout for now.

### Known limits
- An AI agent known only from `[provenance] agent_env` or `[provenance] default` in the config can remove that line in the work tree and
  then run the commands that refuse for an agent. The built-in agent variables cannot be avoided this way.
- `AGENTS.md` is not a protected path by default. To protect it, set `[paths] forbidden_for_agents` to the default list plus `AGENTS.md`
  (setting the key replaces the whole list; docs/CONFIGURATION.md has the default).
- Hook integrity and the trailer are signals, not a security boundary: see docs/ENFORCEMENT.md.

### Added
- `aigate-lite agents-md`: prints a block of instructions for the repository's agent file between two marker lines, assembled from fixed
  sentences, the rule table and the effective configuration (the paths an agent may not change, the task scope when one is set, and
  `[agents] extra`). `--write [FILE]` inserts the block or replaces the one already there, keeps the file's line endings and
  everything outside the markers, and refuses (exit 1, nothing written) for an AI agent, for broken markers, for a path outside the
  work tree and for a symbolic link. `[agents] file` (a text file for agent instructions: `*.md`, `*.mdc`, `*.txt`, `.cursorrules`, `.windsurfrules`, `.clinerules`)
  and `extra` are validated like the other keys (a bad value is a `gate.config_invalid` finding). `aigate-lite doctor` gets an `agents.md` row, and the agent hook refuses `agents-md --write`.
- `--agent-protocol 0|1` on `check`, `audit`, `review` and `ci` (a usage error without `--format agent`); `--format agent` prints protocol 1 by default (see Changed).
- `aigate-lite ci`: check the pull request this CI job is for. It works out the range from the CI variables (`GITHUB_BASE_REF`, the
  event file of a GitHub push or merge queue event, `CI_MERGE_REQUEST_DIFF_BASE_SHA` and `CI_MERGE_REQUEST_TARGET_BRANCH_NAME`
  for GitLab) or from `--range`, prints which one it used (`aigate-lite 0.9.0 · range origin/main..HEAD (from GITHUB_BASE_REF) · 6 files
  +88 −3 · agent trailer on 2 of 3 commits`: before the report in text format, on stderr in every other format) and never guesses a
  branch. For a person and an AI agent alike it reads `.aigate/lite.toml` and `.aigate/baseline.json` as committed at the left end of the
  range (the base branch's tip), so a pull request cannot loosen its own gate; the configured `[[commands]]` never run. A range with any AI trailer, and `--strict`,
  are judged by the AI-agent rules. It appends `verdict`, `risk` and `findings` to `$GITHUB_OUTPUT` when that is set. A base that is not
  in the clone, a shallow cut that hides part of the range, no history joining the head, an empty range from a CI variable (a checkout
  of the base itself) and an unreadable event file exit 2 with the fix (`fetch-depth: 0` for the first three), never a pass. `check
  --range` is unchanged. See docs/CI.md and docs/CONTRACT.md.
- A packaged GitHub Action, `action.yml` at the repository root (a composite action; use it by commit SHA, there is no Marketplace
  listing). Inputs: `version` (required, exact: it installs `aigate-lite==<version>` into a virtual environment and never the latest),
  `sha256` (installs with `--require-hashes`), `strict` (exactly `true` or `false`), `offline`, `upload-sarif` and `args` (passed as data, never to a shell);
  outputs `verdict`, `risk` and `findings`. Every action it uses is pinned by commit. docs/CI.md is rewritten around it: required status
  check, CODEOWNERS for `.github/workflows/**` and `.aigate/**`, `pull_request` and never `pull_request_target`, fork pull requests.
  The release process now publishes the wheel's SHA-256 in the release notes.
- `AIGATE_NO_COMMANDS=1`: `check` skips every `[[commands]]` entry and says so in one note.
- The evaluation harness can build a range of several commits (`[[commits]]` with `message` and `dir`) and run `aigate-lite ci` (`mode = "ci"`);
  two training cases (a range of three commits with an AI trailer on one of them, as a range and as `ci`).

- The check trailer: a third hook, `commit-msg` (installed by `setup` and `install`, checked by `doctor`, removed by `uninstall`),
  adds one `Aigate-Lite: <version> <pass|warn> <human|agent|agent=NAME> sha256:<hash>` line to a commit that passed the check. The
  hash covers the change (not its position, so a rebase keeps it) and the config file; an amend carries two hashes. `aigate-lite ci`
  reports a commit with no trailer as `gate.bypassed` and one whose trailer does not match as `gate.trailer_mismatch` (a WARN for a
  person, a FIX for an AI-attributed commit or under `--strict`; never accepted by a baseline; merge commits and squash commits with
  two or more trailers are exempt). The `ci` source line and `--summary` say how many commits carry a valid trailer, and `--format json` has
  `summary.trailers`. Two new rules (79 in all). `[gate] trailer = false` turns it off; `[gate] trailer_exempt` lists the exemptions.
  A trailer is a signal, not proof. A line counts as a trailer only with the whole shape of one and never as the first line of a
  message; an amend carries the second hash only when the amended commit was itself validly stamped; a squash commit is exempt only
  with distinct well-formed hashes and no AI named by the message, author or committer; the newest 300 commits are checked one by
  one and any older ones are one finding. See docs/CONTRACT.md, docs/CI.md and docs/USAGE.md.
- The evaluation harness can run the hooks for a commit of a range (`hooks = true`) and sets a commit's environment (`env`); three
  training cases for the bypass report.

- `aigate-lite agent-setup claude-code` (also `--remove`, `--list`, `--mode installed|vendored|path`) and the hidden
  `aigate-lite agent-hook claude-code`: a Claude Code `PreToolUse` hook. `agent-setup` adds one exec-form entry (absolute
  interpreter, `timeout` 120, `onFailure: "block"`, matcher `Bash|PowerShell|Write|Edit`) to `.claude/settings.local.json`, tests
  it on a sample before writing, keeps your other settings, is idempotent and refuses for an AI agent. The hook exits 2 with a
  reason for `--no-verify` and `commit -n`, `-c core.hooksPath`, hook-skipping variables (`HUSKY=0`, `SKIP=`, ...), changes to the
  agent variables, plumbing commits (`commit-tree`, `update-ref`, ...), alias and hooks-path writes, `sh -c`, `$(...)` and
  PowerShell `-EncodedCommand` forms of those, and writes to `.git/**`, `.aigate/**` and the Claude settings files (also through
  `Write` and `Edit`); a plain `git commit` is checked in-process by the AI-agent rules. It exits 0 with empty output for
  everything else (it never approves a call), never 1, and a call with a commit or push word in it that it cannot read is refused.
  It also refuses `git am`, a cherry-pick or revert of a stash, a config file git is pointed to (`-c include.path`, `HOME=`,
  `XDG_CONFIG_HOME=`), every spelling of PowerShell's `-EncodedCommand` and of `cmd /c`, shells started by `busybox` and `fish`, and a
  word split by a backslash-newline; a command of more than 2000 parts that mentions git's hooks, a commit or the gate is refused
  as `too-complex`. `git rebase` and the cherry-pick or revert of an ordinary commit are not refused. A stash that reaches a branch
  (`merge`, `reset`, `branch`, `checkout -B`, `rebase` with a stash argument), a write to the global git config, and a generic rule (a
  commit-making word with `--no-verify`, or `commit` with `-n`, in one command, whatever runs it, at every nesting level) are refused too;
  the generic rule has known false refusals (`echo 'use --no-verify on commit'`), listed in docs/AI_AGENTS.md. A hook manager's config or the
  gate's own hook counts as active only when git runs it from the default hooks folder. The hook is a best-effort early refusal layer, not
  a security boundary. Non-git calls return before the heavy imports. `doctor` has an `agent-hook` row; `uninstall` reminds you to remove the entry. Best
  effort: see docs/AI_AGENTS.md for what it cannot see. New page docs/ENFORCEMENT.md. No new rule id.
- The evaluation harness has `mode = "agent-hook"` (a payload and the expected exit code) and six training cases; `bench/bench.py`
  measures the hook (`agent-hook-noop` and three more rows; reported, not gated).
- Hook integrity. `setup`, `install`, `unvendor` and the new `aigate-lite trust --gate` record the hooks they wrote in a signed text file,
  `<git common dir>/aigate/installed` (outside the work tree; HMAC-SHA256 under the result cache's key; no JSON on the hook path). Every
  `check --staged` and `check --push` compares every recorded hook, its own included, before `AIGATE_SKIP` or an empty change can end the
  run: a hook that is gone is `gate.hook_missing`, one that was edited or lost its executable bit is `gate.hook_modified` (two new
  rules, 79 -> 81: a FIX for a person, a BLOCK for an AI agent; `[rules]` cannot change them, `[[allow]]` is ignored for an agent, no
  baseline accepts them). An AI agent is blocked (`(hook record)`) when the record is gone while any hook of ours exists (hooks from
  0.8 included: a person runs `setup` once), when its signature does not verify or its key is missing, when it names another hooks
  folder or lacks a hook that exists; a person gets a note for a signature that cannot be checked, and a FIX for a record that
  does not describe the hooks there. A hook that the hook runner reports as running from another folder (`core.hooksPath`,
  `GIT_CONFIG_COUNT`) is `(hooks dir)`: FIX for a person, BLOCK for an agent. Hooks managed by husky, lefthook or the
  pre-commit framework are not checked. `doctor` has a `hooks.integrity` row (it creates nothing). `ci`, `--range` and `--all` never
  read the record. The check runs inside the hook's own Python process; the signature is checked with the built-in SHA-256 module
  (no `hashlib` or `hmac` import). See docs/ENFORCEMENT.md.
- `aigate-lite trust --gate`: a person approves the vendored `.aigate/aigate_lite.py` as it is. The vendored hooks list the approved
  digests (the last 8) and pass them, with the path of the signed record, to the loader, which hashes the script it is about to run and,
  for an AI agent, starts it only when the signed record also lists those bytes (a person's loader on native Linux skips the hash when
  size, mtime, inode and ctime match the last approved run and a stat file signed with the cache key says so; Windows, macOS and WSL
  hash every time, 3.5 ms for the 864,761-byte gate, because a program there can set a ctime back; an AI agent's never skips). A script that is not listed does not run: the
  commit or push stops with `the vendored gate ... changed since it was approved` and the review-then-`trust --gate` fix (a
  person's `AIGATE_SKIP=1` skips it without running it). Bench rows `A-integrity`, `A-integrity-cold`, `A-integrity-agent`.

### Changed
- `--format agent` is protocol 1: the first line is `AIGATE protocol=1 verdict=... risk=... exit=... who=agent|human`, a finding line can end
  in ` | can_autofix=yes` (`aigate-lite fix` really changes it) or ` | ask_human=yes` (only a person can resolve it), there is exactly one
  `NEXT` line before `TOOL` and `END`, the text of a finding is cut to 120 characters on one ASCII line and the `fix:` sentence is always the
  tool's own. Verdicts, findings and exit codes are unchanged. `--agent-protocol 0` prints the 0.8 layout byte for byte for one minor
  release. The agent hook's report for a stopped commit is protocol 1. The grammar and the `NEXT` rule are in docs/CONTRACT.md.
- `.claude/settings.json` and `.claude/settings.local.json` are in the default `forbidden_for_agents` and in the files the gate
  watches: an AI agent that stages one gets `scope.forbidden_path` (BLOCK); for a person it is the `gate.config_changed` warning.
  A config that sets `forbidden_for_agents` itself keeps its own list.
- A commit whose message names an AI (`Co-Authored-By: Claude`, an `Aigate-Lite: ... agent` trailer, ...) is now checked again by the
  AI-agent rules in the `commit-msg` hook, so a person's `pre-commit` result cannot be kinder than the message's own claim; the hook
  stops the commit when that check fails. Every commit made with the hooks installed now carries a trailer line (`[gate] trailer =
  false` turns it off).
- `aigate-lite setup`, `install`, `unvendor` and `trust` (also `trust --gate`) refuse to run for an AI agent (exit 1, nothing written):
  recording the gate's hooks and approving commands or the gate are a person's decisions. `trust` used to look only at the built-in
  agent variables; it now honours `[provenance] agent_env` too, like `baseline` and `scope`.
- The vendored and path hooks start Python with `-I` for an AI agent (PYTHONPATH and the user site are ignored, as the installed hook
  already did) and `-P` for a person; an agent that only `[provenance] agent_env` declares is known to the hook as it was when
  `setup` wrote it (no process is started for it). The hooks no longer start `tr` for a person (it ran only to read `AIGATE_PROVENANCE`; now it runs
  when that variable is set).
- After a `git pull` brings a different `.aigate/aigate_lite.py`, commits and pushes in a repository with vendored hooks stop until a
  person approves it with `aigate-lite trust --gate` (a repository whose hooks came from 0.8 keeps running the copy as before until
  `aigate-lite setup` is run again).
- A hook you edited by hand after `setup` is now reported as `gate.hook_modified` until `setup` records it again (a hook you want to
  keep changed belongs in `<hook>.local`, which the hook runs first and which `doctor` notes when it appears later).
- `examples/github-actions.yml` uses the action pins of this repository's own workflows (checkout v7.0.1, setup-python v7.1.0).

## 0.8.0 — 2026-12-11: faster start-up, an opt-in audit cache, files not fully scanned are counted and listed

### Added
- Resource limits that are never silent. The per-file rules can now have a time limit: `[gate] file_time_limit = 20` seconds a file. It is off by default
  (in the commit and push hooks too), so nothing changes until you set it; `0` is off; fractions are allowed; a bad value is a
  `gate.config_invalid` and the default (off) is used. With a limit on, the rules of a timed-out stage are not reported for that file:
  it is listed and gets one new `gate.not_scanned` finding ("time limit (20s) reached; the secrets checks completed, N other
  rules did not": a WARN for a person, a FIX for an AI agent) and the run goes on with the other files. All the secrets
  checks of a file (provider keys, folded, split and encoded keys, generic secrets) run first, outside that limit, under a 30-second
  cap: a file that hits it is a FIX for a person and a BLOCK for an AI agent, and a key found before the cap is still a BLOCK. An AI agent's config is read from HEAD, so it cannot raise the limit. The deadline is a monotonic clock
  checked between rules and inside the loops, with no signal or thread.
- One accounting of everything that was not fully scanned: binary files, files over 1 MB, lines over 4,000 characters, files that are
  not valid UTF-8 and files that timed out. The text report adds `3 files not fully scanned (use -v)` to its last line (`-v` lists the
  paths and reasons), `--format json` has a new key `not_scanned: [{"path", "reason"}]` (reasons `binary`, `oversize`, `long_line`,
  `undecodable`, `timed_out`), SARIF has `properties.notScanned` and `--format github` counts them on its last line. Binary files are listed in `not_scanned`
  without a finding (as before, for a person and for an AI agent alike). Every other reason also gets a `gate.not_scanned` finding:
  a WARN for a person, a FIX for an AI agent. These files were skipped silently before. The new rule is the 77th; its fix hint says to use `[paths] ignore` for generated files. See docs/CONTRACT.md.
- `AIGATE_PROFILE_CHECKS=1` prints the 10 slowest (check, file) pairs of a run to stderr, and `python eval/run.py --slowest` prints them
  over the training corpus (the nightly evaluation uses it). Nothing is timed without it beyond what the time limit needs.
- Four adversarial evaluation cases: a key in a generated 2 MB single line, a file that times out, a binary file that holds a
  key-shaped run, and a file that is not UTF-8.
- The result cache (opt-in, off by default) now has an `"audit"` mode and a better format. `[gate] cache = "audit"` turns it on for
  `audit` and `check --all` only (not for the commit hook, a range, or a CI runner), `true` and `--cache` still turn it on for
  every `check`, `false` (the default) and `--no-cache` turn it off. With it on, a file that was found clean is not checked again
  while its git blob id is unchanged, and the text report says so: `(N files from cache)`. The output is the same with and
  without the cache (JSON, SARIF, GitHub annotations and agent format, and the exit code, apart from `stats.seconds`); CI
  compares both on every training case (`python eval/run.py --cache-compare`). `[gate] cache_max_mb = 50` (oldest entries are
  removed above it). `doctor` shows whether it is on (and how to turn it on), the entries and the size, and creates nothing.
  See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for what is stored and when an entry is used.
- `bench/bench.py --audit-100k RUNS` times `check --all` over a generated 100,000-line repository with the cache off, cold and warm.
- `AIGATE_NO_BYTECODE=1` turns bytecode reuse off for path and vendored hooks (for debugging).
- `bench/bench.py`: the hook start-up row (`startup-hook`) is now measured on Windows too, `--against` also measures
  `python -c pass` in the same interleaved run and prints start-up as a multiple of it, `--startup-ratio X` fails a run above X
  times, and the pull-request budget (`--budget`) fails the start-up row when its median alone is more than 30% slower than
  the base. `--section TITLE` adds one machine's run to `docs/PERF.md`.

### Changed (behaviour you will notice)
- The result cache is now stored as 256 signed shard files (`results-v3/`) with one signature per entry, written without losing
  entries when two runs overlap; the old `results-v2.json` is deleted on the first save. `gate.cache` accepts `"audit"`; any other
  non-boolean value is reported as `gate.cache must be true, false or "audit"`.
- The result cache stores clean verdicts only, never a finding. A file with any finding is checked again on every run, in every
  mode, and no message, key, name, line or number of your source reaches a cache file (an earlier design stored findings; it
  could not be made safe, because a finding's text can respell a constant that was on the line). An entry that carries a finding
  is ignored. The lexer note a check produced is stored and replayed so `-v` output does not depend on the cache.
- A detected AI agent's run never reads or writes the result cache or the symbol index, and creates no cache folder or key, also
  when the agent is only found from a commit trailer. Before, an agent could read entries, and any program running as you could
  write one for it that said "clean" (shown by forging an entry for a file with a provider key). The provider-key patterns (a key
  written out, a private key block) are never cached; keys written as a string operation or encoded are, so a forged entry can
  hide those from a person's run (docs/AI_AGENTS.md says so). `"audit"` is off when `CI` or `GITHUB_ACTIONS` is set, and a cache
  directory inside the repository turns the cache off for the run.
- Faster start-up on every system. On Windows with Python 3.12.10 a hook's `--version` run takes 133.5 ms instead of 163.8 ms
  (median of 40 interleaved pairs against the previous release; 3.5 times a bare `python -c pass`, was 4.3 times), and on Linux
  under WSL2 68.3 ms instead of 79.2 ms. The gate no longer loads `json`, `subprocess` or the TOML reader until a command needs
  them (`--version` loads none of them; a text-only commit in a repository without `.aigate/lite.toml` never loads the TOML reader), and it no longer
  loads `shutil` (and with it `bz2`, `lzma` and `zlib`) just to find the terminal width. Output is unchanged, byte for byte,
  including `--help` at any terminal width. `ast` and `inspect` are still loaded on every run: `dataclasses` pulls them in, and
  the rule table and the checker list are built from dataclasses when the file is imported.
- A hook installed in path or vendored mode (`install` or `install --vendor`) that cannot reuse cached bytecode now starts the
  script in a second Python process instead of compiling it inside the loader. (Hooks installed in installed mode, the default
  for a pip or pipx install, do not use the loader; Python's own bytecode cache serves them.) That is the case when the hook sees an AI agent (`CLAUDECODE`, `AI_AGENT`, `GEMINI_CLI`, `AIGATE_AGENT` or
  `AIGATE_PROVENANCE=agent` in its environment; the hook runs before any config is read, so it does not see a variable declared
  only in `[provenance] agent_env`), when `AIGATE_NO_BYTECODE=1` is set, when the directory cannot
  be used, or when it lies inside the repository. In those runs nothing is read from or written to the bytecode directory. On
  Python 3.12 the loader's own compile of the 12,000-line file took more than three times as long as Python takes to read it as
  a script (many f-strings make the string parser slow). On Windows, for an agent's `--version`, the median is now 376.7 ms
  instead of 724.3 ms, against 272.0 ms for running the script by hand (25 interleaved runs): about 105 ms more than the script
  alone, for the extra process. For a one-file `check --staged` it is 569 ms instead of 894 ms (script alone: 457 ms). Only a
  missing or out-of-date `.pyc` in a usable directory is still compiled in the loader, once. The second process gets the same
  arguments, environment, standard streams and `-P` or `-I` flag; its exit code is passed on as it is (a POSIX signal death
  becomes 128 plus the signal number, a Windows status such as 0xC0000409 stays that value). The result for an AI agent is never
  softer than for a person.
- On Windows the loader's bytecode directory (`%LOCALAPPDATA%\aigate-lite\pycache`, or `AIGATE_CACHE_DIR`; path and vendored
  hooks only) is used only when it lies
  inside your user profile (`USERPROFILE`). Windows permissions are still not checked; this was accepted as private enough.

### Fixed
- With the result cache on, the lexer notes (`lang.fallback`) disappeared from `-v` output for a file served from the cache,
  and a file whose lexing or structure analysis timed out could be remembered as clean for 14 days. Notes are now stored and
  replayed, and a file on which a parser or lexer gave up is never stored.
- The old text of an edited file was judged with the new file's parse when the baseline decides how many findings an edited line
  keeps (`staged`, `range` and `push`), so a new copy of a baselined finding on a replaced line could be accepted (and the
  answer depended on the cache). The old and new texts are now parsed and lexed separately; such a copy is reported.

## 0.7.0 — 2026-11-22: baseline on push, encoded keys, text inside JS/TS and Go strings

### Added
- Provider keys hidden behind a decoder call are found and block, for a person and an AI agent alike. The message names the
  step, for example "base64-decoded from a literal". Covered: Python `base64.b64decode` (and its URL-safe and related forms),
  `bytes.fromhex`, `binascii.unhexlify`, `codecs.decode` with rot13, hex or base64, and a reversed literal; JS/TS `atob`,
  `Buffer.from(x, "base64" or "hex")` and `.split("").reverse().join("")`; Go `base64` decoders and `hex.DecodeString`. Up to
  two decoders in a row. A key built from literal pieces in a few statements of one file (pushed, appended or added with
  `+=`, then joined) blocks too. Literals over 4,096 characters are skipped, and `-v` shows the skip. Custom decoder functions
  and values read at run time are not followed (see "Limits" in the README).
- New rule `gate.baseline_changed` (warn): a change edits `.aigate/baseline.json`; the entries it adds do not apply to that
  same change. 76 rules in total.
- New setting `[baseline] apply_on_push` (default `true`). See "Changed" below.

### Changed (behaviour you will notice)
- A person's push, and a check of a commit range, now honour the committed baseline. Only entries that were already committed
  before the change count; entries added inside the change never hide that change's own findings. A first push to an empty
  remote uses the baseline at the pushed commit. When the tool cannot tell what the remote already has, no baseline applies.
  An AI agent's push is never softer than a person's. Set `apply_on_push = false` for the older behaviour.
- JavaScript, TypeScript (`.js .mjs .cjs .ts`) and Go: `security.weak_crypto`, `secrets.generic`, `code.todo` and the
  `suppress.*` rules no longer fire on words inside a string, a template literal or a Go raw string. This is the same change
  Python had in 0.6.1, and it applies to a person and an AI agent alike. Provider keys and connection-string passwords still
  fire inside strings, as do a real `password = "..."` assignment and a weak algorithm named as an argument
  (`createHash("md5")`). Files with JSX (every `.jsx` and `.tsx`, and any JS/TS file containing a closing tag, `/>`, `<>` or
  `<!--`) keep the old line reading. From the first sign that the reader may be wrong (an unclosed quote, a quote straight
  after a name, a string that looks like code, a slash that could be a division or a regular expression) the rest of the file
  is read the old way, so a reading mistake can add a warning but cannot hide one.

### Project and evaluation
- CI runs the test suite in parallel on four legs for a pull request; the full matrix of operating systems and Python versions
  runs nightly. The property tests use a fixed seed in pull requests and a random one at night.
- The evaluation report counts held-out failures by rule. A release tag is refused when `eval/scoreboard.json` does not
  match the version and case counts.
- New held-out cases, written without seeing the code, measure the new detections: of 82 held-out cases, 21 failing keys
  remain (10 of them in `secrets.hardcoded`, 4 missed and 2 too strict in `security.weak_crypto`, 2 too strict in
  `secrets.generic`). The encoded-key detection did not lower the held-out `secrets.hardcoded` count.

## 0.6.1 — 2026-11-16: command-level fixes (found by a reviewer running the commands, not by the test suite)

### Added
- `aigate-lite fix --all` fixes the tracked files (what `audit` reads), with the same three rules and a diff first; the edits are
  staged, not committed. `fix --allow-pass` replaces a debugger line that is the only statement in its block with `pass`
  (default: left for you).
- `check` and `audit` print a second `next:` line that names `aigate-lite fix` (or `fix --all`) and how many findings it can
  change, only when it can change at least one.
- A text `check` or `audit` that left files out says so: "N files here are not tracked by git and were NOT scanned; run
  `git add -A`" (not in a hook run, in JSON or in the agent format).
- One line on stderr when the repository is not the current folder: "using the git repository at <root> (you are in <cwd>)".
- `setup` and `install` stop in a folder that is inside a repository but tracks none of its files, and ask for `--yes`;
  `doctor` warns about the same case.
- When a hook of another tool is already there, `install` prints its first line and what it looks like (the pre-commit framework,
  husky, lefthook, git-lfs, another aigate-lite, unknown), then the `--force` explanation.
- An unknown command suggests the closest one (`did you mean aigate-lite check?`); `update` and `upgrade` say
  `pip install -U aigate-lite`.
- `review --pr` without `GITHUB_BASE_REF` says which range it reviewed, and exits 2 asking for `--range` when its guess is empty.
- Python: the line checks read the file with the standard library's tokenizer (`python_lex`), so a line can be told apart as
  code, string or comment.

### Changed (behaviour you will notice)
- `fix` says why it changed nothing ("nothing staged", "N findings are in committed files (fix works on staged changes; use
  --all)", "N FIX findings need a manual change: <rules>"), and one unsafe line no longer skips its whole file: the safe edits
  are applied and the skipped lines are listed with file:line and the reason.
- An AI agent cannot run `scope set`, `scope add`, `scope clear` or `uninstall` (exit 1, like `baseline` and `trust`);
  `scope show` still works. The hint for `scope.out_of_scope` that an agent sees says to ask the human to widen the scope.
- `baseline` ends with the two git commands, on one `next:` line. An uncommitted `.aigate/baseline.json` is reported as not
  applied yet, and `audit` no longer suggests writing a baseline in that state.
- `-q` prints the normal report layout (only the findings that stop the commit, with a `next:` line) and no longer recommends
  `git commit --no-verify`.
- `--config FILE` that does not exist is an error (exit 2) naming the path; a config error or version-pin finding names the file
  that was read, not always `.aigate/lite.toml`.
- `init` and `setup` detect the project from the working tree (respecting `.gitignore`), so a new repository is detected before the
  first `git add`; `setup` prints one next-steps block.
- Python, a person and an AI agent alike: `code.todo`, `security.weak_crypto`, `suppress.lint`, `suppress.type` and
  `secrets.generic` no longer fire on text inside a string literal, and `security.weak_crypto` no longer fires on a comment. A
  provider key or a connection-string password inside a string still fires. On this repository's own audit a person's findings
  went from 120 to 52.
- `unittest.skipUnless` is a conditional skip for a person, like `skipIf` and `pytest.mark.skipif` (a warning with the hint); an AI
  agent's result is unchanged.

### Fixed
- `aigate-lite audit | head` exits with the verdict's exit code and prints nothing on stderr (it exited 2 or printed
  `BrokenPipeError`).
- `unvendor` exits non-zero unless the pre-commit hook really is the installed kind afterwards.

## 0.6.0 — 2026-11-15: the evaluation harness, two rounds of fixes measured against it, and a written contract

### Changed (behaviour you will notice)
- New `[paths] sensitive_exclude` (default `examples/**`, `docs/**`): a person's finding there is not escalated by the
  sensitive-path rule, even under `auth/`. An AI agent's finding is still escalated. Set `sensitive_exclude = []` to turn it off.
- An AI agent is no longer shown the `[[allow]]` route (its configuration is read from HEAD, so it cannot add the entry). For a
  BLOCK on a key and for the `next:` line of any other BLOCK it is told to stop and ask the human: a person must add the allow
  entry. The text a person sees is unchanged.
- A `gate.error` finding (a check that failed internally) is a BLOCK for an AI agent whatever `[gate] fail_closed` says. The
  setting still softens it to a warning for a person.
- A person is told, not stopped, for these false positives, all measured on labelled cases: a `user:user` localhost DSN in CI
  config, a `user:user` DSN built with `%s` in a test, a path-shaped secret name in a test, a prefix literal joined to a call in a
  test, a value made only of lowercase words (documentation, or a JSON key's value in a test), a word-and-number test id, and
  `Math.random()` in an e2e or mock file outside sensitive paths. An AI agent's result is unchanged; the same shapes with a real
  secret still warn or block for everyone.
- `suppress.security` for a Go `//nolint:gosec`: a justified directive (a reason of 4 or more words that is not a bare "false
  positive", "ok", "ignore" or "intentional") is a FIX for a person under a sensitive path, where a bare one is a BLOCK. An AI
  agent's result is the same as before: FIX elsewhere, BLOCK under a sensitive path, whether the directive is justified or bare.
  Outside sensitive paths a bare or a justified directive is a FIX for everyone.
- A private key file gives one BLOCK. The BLOCK prints a ready `[[allow]]` snippet with the fingerprint to fill in (to a person);
  an allow entry for `secrets.hardcoded` removes it. The duplicate `secrets.env_file` finding for the same file is gone.
- The `next:` line for a BLOCK that is not a secret no longer says "secrets cannot be baselined". It gives advice for that
  kind of finding, with the `[[allow]]` route and an `aigate-lite explain` pointer. Secret-only wording is unchanged.
- `check --format json`, `sarif` and `github` with nothing staged print a valid empty report (they printed nothing before).
  Exit code is still 0; text and agent output are unchanged.
- `security.weak_crypto` also matches camelCase names (`sessionToken = Math.random()`, `sha1(userToken)`). Names such as
  `tokenizer` and `passwordless` stay quiet.
- SHA-1 or MD5 of a secret-word variable in a test file is a WARN for a person, including under sensitive paths. An AI agent's
  result is unchanged.
- `review.claim_mismatch` counts a change to a TypeScript or JavaScript exported function's parameter count as a signature
  change (review command only; the commit hook does not run it).

### Fixed
- A provider key on a line longer than 4,000 characters is found again (only the provider-key patterns run on such lines).
- `deps.hallucinated` no longer blocks, for a person or an AI agent: `import annotationlib` and `compression` (standard library
  from Python 3.14, on a running Python that is older); the words `from "x"` inside a JavaScript string or comment (a test title);
  a module that a test file writes to a temporary directory and then imports. A made-up package in real code still blocks, and a
  line the lexer cannot read (an unterminated quote) now counts its imports as code.
- The environment scan no longer reports `__pycache__` as an importable name.
- `tests.skip_added`, `secrets.hardcoded` and `security.eval` miss fewer disguised cases (see Added).

### Added
- A provider key split over constants is folded and checked like a plain literal. Python: `"AKIA" + "..."`, `"".join([...])`, a
  constant-only f-string, adjacent string literals. JavaScript and TypeScript: `"A" + "B"`, a template literal whose `${}` holds
  only a string literal, `["A", "B"].join("")`. Go: `"A" + "B"`, `strings.Join([]string{...}, "")`, `fmt.Sprintf` with constant
  arguments. A line with 60,000 constants is checked in about a second.
- `secrets.generic` also reports a secret-word name (`password`, `secret`, `token`, `api_key`, ...) assigned a multi-word string
  literal with spaces, such as `db_password = "correct horse battery staple"`, in source that is not a test, documentation or a
  translation file: FIX for a person and for an AI agent. A value that reads as a sentence, a label, a placeholder, a message or a
  pointer to where the value lives ("stored in vault") is not reported. Known limit: it is English-only.
- An AI agent gets a WARN when a made-up import in a test file is excused because the same function writes that module; a person
  is still told nothing (the excuse is real for a person, and an agent could fake it).
- `review.claim_mismatch` also checks four kinds of claim in a commit message, warning only when the diff clearly contradicts
  them: "add tests" (the test files gain no test code), "remove the unused X" (the diff removes nothing), "handle the error" (no
  error-handling line anywhere), and "fix the nil check in F" (no nil check anywhere). Reverts and messages about tests are
  skipped. It stays silent when unsure.
- `tests.skip_added` follows a skip mark kept in a name (`later = pytest.mark.skip(...)`, `from pytest import mark as m`) and
  reports it at the alias; `security.eval` sees `__builtins__['eval']`, `builtins.eval` and `getattr(builtins, 'eval')`.
- `schema_version` in `--format json` output (same value as `schema`); exit codes, JSON keys, rule-id stability, SemVer and the
  deprecation policy are written down in `docs/CONTRACT.md` and tested.
- An evaluation harness in `eval/`: a fixed corpus of real, seeded, adversarial and clean cases with frozen labels, a held-back
  holdout set, dated registry snapshots for the clean repositories, a runner (`py eval/run.py`), a scoreboard, and a ratchet that
  fails on any regression. CI runs the offline families; a nightly workflow runs the full corpus on three operating systems.
- `bench/bench.py --budget PCT`, used by the pull-request performance job in CI; property tests for the parsers
  (`tests/test_fuzz.py`, needs the dev-only `hypothesis`); issue and pull-request templates, `CONTRIBUTING.md`,
  `docs/FALSE_POSITIVES.md`, `SECURITY.md`.
- The README accuracy section is generated from `eval/scoreboard.json` by `scripts/gen_accuracy.py`.

### Tests
- `tests/test_secrets_deps.py` expectation changed to match the one-BLOCK-per-key-file behaviour (intended).

### Not in this release
- A Go data-gated `t.Skip` is still a FIX for a person. A message-text rule was rejected by two independent reviews.

## 0.5.1 — 2026-11-13: fix every known error (network/TLS, Windows, JS/TS precision, metadata, docs, tests)

### Fixed
- **Correctness: a local error no longer hides real findings.** With `SSLKEYLOGFILE` pointing at a file that cannot be
  written (seen on Windows: a `\\?\Volume{...}\virtual_file.log` path), `ssl.create_default_context()` raised
  `PermissionError`, every registry lookup failed, and the report turned real `deps.vulnerable` findings into
  `deps.unverified` "could not reach" warnings. Now:
  - one TLS context per run: when the default context cannot be built, the same verifying context is built without key
    logging (certificate and hostname verification stay on) and one note says `SSLKEYLOGFILE=<path> cannot be written;
    continuing without TLS key logging`. Every lookup passes that context explicitly.
  - a failure on this machine (a file, a permission, an environment variable) is never reported as "not reachable" or
    "could not reach": one note names the cause and says package and vulnerability checks did NOT run. For a person in the
    default mode no `deps.unverified` line is added for it; an agent, and `[gate] offline = "block"`, keep the finding,
    with the local cause in its message (nothing that blocked before passes now).
  - an unwritable lookup cache: lookups still run with an in-memory cache and one note names `AIGATE_CACHE_DIR`. The cache
    path is used as given.
  - many `deps.unverified` warnings in a person's text report print as one line with the count ("package and
    vulnerability checks did NOT run"); `-v`, JSON and an agent's report keep every line.
  - `doctor`: a new `tls` check names `SSLKEYLOGFILE` with the PowerShell and sh commands to fix it; the network check
    reports the real exception class, and a local error is no longer "not reachable".
- Started by a Python older than 3.11, aigate-lite prints one line, `aigate-lite needs Python 3.11+; this is 3.X. Try:
  py -3.12 -m aigate_lite ...` (`python3.12` outside Windows), and exits 2.
- `setup` in a repository with a vendored copy printed "copied the gate" and then "stays vendored". Now one message says
  the copy was updated from version X to Y, or is unchanged, and names `aigate-lite unvendor`. A vendored copy NEWER than
  the running tool is never overwritten: it is kept, with a warning.
- Tests no longer assume a git checkout of the project: the hidden-character scan and the repository-hygiene tests walk
  the tree in an unpacked sdist or zip (the checks still run there). The sdist now carries the test suite (`MANIFEST.in`).

### Changed (people only; an AI agent's result is unchanged, each with a test)
- `tests.skip_added` (JS/TS): a conditional skip is a warning: `test.skip(<condition>, ...)`, `test.fixme(<condition>)`,
  a skip inside an `if`. Gated on the environment (`process.env`, or a variable read from it): the usual hint. Gated on
  data (`.count() === 0`, `.length`): "assert the precondition instead of skipping". `test.skip('name', ...)`, `it.skip`,
  `describe.skip`, `xit` and a reason that says flaky/broken/TODO stay a fix. `test.fixme(...)` is now detected at all.
- `e2e/`, `tests-e2e/`, `__mocks__/`, `mocks/`, `*.mock.*`, `mock-*.{js,mjs,cjs,ts}`, `playwright.config.*`, `cypress/`,
  `cypress.config.*`, `vitest.setup.*`, `jest.setup.*` are test context: `secrets.generic` is a warning and
  `code.console_log` is off there. Provider-shaped keys still block everywhere.
- `security.weak_crypto`: HMAC with SHA-1 (or MD5) is not flagged (`createHmac('sha1'`, `hmac.new(..., hashlib.sha1)`,
  `hmac.New(sha1.New, ...)`, `HmacSHA1`). Plain SHA-1/MD5 of a secret and `Math.random()` for a token are still flagged.
- `deps.version_cooldown` (npm range): a committed lockfile (`package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`,
  `bun.lock`) that pins an older version makes it information only ("npm ci / pnpm install --frozen-lockfile uses the
  lockfile"). Without a lockfile the warning stays and suggests committing one.
- `secrets.generic`: a localhost connection string in documentation is information only.
- PyPI metadata: a description that says what the tool does, classifiers, Issues / Changelog / Documentation URLs and
  more keywords. `scripts/release_check.py` fails a build without them (or with a `License ::` classifier).
- README: a new first screen (what it is, the five things it catches, a three-line install, PyPI badges), installed
  commands first with a Windows (`py`) form for every `python3` example, a troubleshooting table, absolute links (the
  README is the PyPI page). A test ties the README's rule count to the rule table.
- Tool messages that print a `python3 .aigate/aigate_lite.py` command (husky, lefthook, pre-commit, core.hooksPath) also
  print the Windows form.

### Removed
- The `aigate` console script (an alias of `aigate-lite`): an unrelated PyPI project is named `aigate`. Use `aigate-lite`
  (or `python -m aigate_lite`); hooks never used the alias.
- The author's email address from the package metadata.

## 0.5.0 — 2026-11-12: the reviewer (Phase 6A) and visible credit (Phase 7A)

### Release workflow (PyPI Trusted Publishing)

No change to the tool itself. `.github/workflows/release.yml` builds on a `vX.Y.Z` tag, tests the built wheel on three
operating systems, and publishes with PyPI Trusted Publishing (OIDC; no token or secret). `scripts/release_check.py` holds
the guards (tag equals `__version__`, built metadata, wheel contents). How to release: `docs/RELEASING.md`.

### Visible credit (Phase 7A)

Additive only: no result, verdict, exit code or hook behaviour depends on any of this. Nothing is sent over the network.

#### Added
- Text reports (`check`, `audit`) that print a finding end with one credit line (`aigate-lite by Hitarth Khatiwala ·
  Apache-2.0 · <url>`); `review` text always does. Not on a clean pass, not with `-q`, not in `--format github`.
- `review --format md` ends with `Reviewed by [aigate-lite](<url>) <version>`.
- JSON (`check`, `audit`, `review`): top-level `"author"` and `"url"`. `"tool"`, `"schema"` and every other key and type are unchanged.
- Agent format: one `TOOL aigate-lite <version> <url>` line directly before `END` (also on a pass and with nothing staged).
  The first line and `END` are as before.

#### Changed
- Tests that pinned the old output were updated: the golden text snapshots (one more last line when a finding is
  printed), the agent-format tests (the extra line), the "reports stay free of the credit" test (now: one line, with
  the exceptions above) and the review JSON key set.

### The reviewer (Phase 6A)

`aigate-lite review` reads a change like a careful senior reviewer and checks it against the rest of the repository. The
gate (block/fix/warn) is unchanged and the commit hook does not run any of this (it is not slower). The version in the code
is 0.5.0.

### Fixed (after the ATLAS trial)
- `secrets.hardcoded`: a private-key BEGIN marker quoted in a Go doc comment and followed by prose no longer blocks. The body check now reads whitespace-separated words per line: a body is consecutive lines made
  only of base64 words (one of 40+ characters with a digit, 60+ in all); prose ends the search. Real keys in Go raw strings,
  Python triple-quoted strings, JS template literals and comment-prefixed keys still block, and an END marker still counts.
  An agent's change is never judged more softly.
- `tests.missing_for_change` skips Go `main()` and `init()` and anything under a Python `if __name__ == "__main__":` guard.
- `doctor` compares the SHA-256 of the vendored `.aigate/aigate_lite.py` with the running file (line endings aside), not only
  the version: two builds with one version number no longer report "vendored copy matches".

### Changed (behaviour you will notice)
- **"Core" default for people.** `size.*`, `perf.*` and `code.duplicate_block` are off for a person's change unless `[rules]`
  names them (exactly or by glob) or `preset = "strict"` is used; AI agents always get them. `audit --strict` and
  `check --strict` give a person the agent's rule set; `baseline` records them so an agent's later change is not flooded.
  `explain` and the `init` config say so. An explicit `[rules]` setting wins either way.
- `__version__` is 0.5.0 (it was 0.4.0 while this changelog said 0.5.0). README: 75 rules, language coverage for Go and JS/TS.

### Added
- `aigate-lite review [--staged | --range A..B | --pr] [--format text|md|json|agent]`: Summary, Must fix, Should check,
  What looks good, Verdict. JSON has a versioned schema (`"schema": 1, "kind": "review"`). `--pr` takes the target branch from
  `GITHUB_BASE_REF` / GitLab variables and the title and text from the CI event; `--message` supplies a message for a staged review.
- `check --deep`: the gate's normal report with the reviewer's findings added (not with `--all`).
- Six rules, a warning for people and a fix for AI agents (`review.claim_mismatch` warns for both): `api.unknown_symbol`,
  `api.bad_call`, `api.broken_caller`, `tests.missing_for_change`, `review.claim_mismatch`, `code.error_check_removed`.
  Each needs a parsed file and says nothing about dynamic modules; see README, "The reviewer".
- A symbol index (Python via `ast`, Go and JS/TS via the lexer) cached by git blob id in the cache directory
  (`symbols-v1.json`, signed with the result cache's key). Nothing is imported or run.
- `[review] test_map` maps source globs to test locations. `bench/precision.py --review`, `bench/review_cost.py`.

### Changed
- `aigate-lite setup --help` described hooks as "(vendored)"; it now states the real default (installed tool, or a vendored
  copy for a loose script or an existing `.aigate/` copy). The README says the same.

## 0.4.0 — unreleased: precision (Phase 4A)

Driven by an audit run of a 553-file Go repository (`check --all`: 4 block, 67 fix, 341 warn, about 70% judged noise).
People get the softer treatment; **an AI agent's change is held to everything it was held to before** (and bare
`//nolint` is now a fix for everyone).

### Changed (fewer false positives)
- `secrets.generic` ignores `$VAR`, `${VAR}`, `$$VAR`, `%VAR%` (environment-style names) for everyone. For people an identifier
  label (`reset_password`, `missing-token`) and, in documentation, a `dev-...` placeholder are information only.
- `secrets.hardcoded`: a private-key marker needs a base64 body or its END marker; `strings.Contains(s, "-----BEGIN ...")`
  no longer blocks. Documentation files keep the old behaviour. `secrets.env_file` is unchanged.
- Generated files (`Code generated ... DO NOT EDIT`, `@generated`, `*.pb.go`, `*_generated.*`, swagger `docs.go`, minified
  and vendored paths) skip size, copy-paste, loop and placeholder rules for people. Secrets, dependencies and syntax still run.
- `code.duplicate_block`: import/use blocks and SQL files are ignored and the default minimum is 8 lines (people only).
- `[limits.tests]` (`function_lines` 120, `complexity` 15, `file_lines` 1500) applies to a person's change to test files;
  table-driven data rows count a quarter. The general limits are unchanged for everyone else.
- `tests.skip_added`: environment-gated skips are warnings for people, with a hint to make CI fail when they fire.
- Suppressions: a Go `//nolint:<linter> // <reason>` stays a warning, a bare or reasonless one is a fix; a justified
  `type: ignore[code]  # why`, `@ts-ignore why` or `no cover - why` is a warning for people. Security suppressions stay fixes.
- `security.sql_injection` in Go tests built from identifiers (`table`, `role`, `schema`, DDL/GRANT) is a warning for people.
- `deps.vulnerable` names the fixed version, tells you which tool shows reachability (never run), and a `// indirect` Go
  requirement is a warning for people.

### Added
- `check --all` / `audit`: `--summary` (per rule, per top directory, biggest files), `--group-by rule|path`,
  `--max-findings N`, and a closing line that points at `aigate-lite baseline`. JSON gains `summary` and `truncated`.
- Findings with action `pass` are information only (`allowed: "info only"` in JSON).
- Bench scenario G (`check --all` over a generated 500-file polyglot repo, recorded, not gated); `bench/precision.py` and
  `tests/precision_fixtures.py` (synthetic fixtures, before/after counts).

### Faster
- `check --all` on scenario G: about 1.7 s to about 1.37 s (per-path memoization of the ignore/test globs, which ran per
  added line) plus a literal prefilter in front of the provider-key patterns.

### Installed mode (Phase 5A)
- Hooks can now run an installed `aigate-lite` (pipx, uv tool, pip) instead of a copied script. The installed-mode hook never
  records where the package lives. It tries `$AIGATE_BIN` (ignored while an AI agent runs the commit, like `AIGATE_PYTHON`),
  `aigate-lite` on PATH, the Python pinned at install with `-P -m aigate_lite`, then any Python 3.11+ that can import it,
  and otherwise stops with "aigate-lite is not installed; run: pipx install aigate-lite (bypass once with git commit
  --no-verify)". A candidate that cannot be executed (a moved or removed venv) falls through to the next.
- `install --mode installed|vendored` (`--vendor` is the same as `--mode vendored`). `setup` uses installed mode when this copy is an
  installed package and otherwise vendors, as before (a loose `aigate_lite.py` cannot be found again by name). A repository that
  already has `.aigate/aigate_lite.py` stays vendored and `setup` says how to switch.
- `aigate-lite unvendor`: rewrites the hooks for installed mode and prints, never runs, `git rm .aigate/aigate_lite.py .aigate/NOTICE`.
- `[gate] requires = ">=0.4,<0.5"`: older than the minimum blocks (`gate.version_too_old`) with an upgrade command, newer than
  the maximum warns (`gate.version_too_new`). Release numbers only; an agent's commit is judged by the copy in HEAD.
  `init` and `setup` write the running version's minor range. Two new rules (69 in total).
- `doctor` gains an `install` check: hook mode, running version (installed package or loose file), vendored copy and the
  requires range. A hook in installed mode that cannot find the tool is a `python.hook` failure.
- The version has one source, `__version__`; pyproject reads it with `[tool.setuptools.dynamic]`.
- `bench/installed.py`: startup of installed vs vendored mode.

### Fixed
- macOS: Go env file read from `~/Library/Application Support/go/env`; a hook test no longer needs coreutils beside git.

## 0.2.2 — unreleased: easier commands and attribution

### Added
- `aigate-lite setup`: `install --vendor` plus a starter `.aigate/lite.toml` (never overwrites an existing one);
  `--preset` and `--force`. Also copies `NOTICE` into `.aigate/`.
- `aigate-lite audit`: shortcut for `check --all` (same options as `check` except the target selectors).
- `aigate` console script (alias of `aigate-lite`) in `pyproject.toml`.
- Attribution: SPDX/copyright header, `__author__`/`__license__`/`__url__`/`ATTRIBUTION`, a `NOTICE` file, Apache-2.0
  metadata in `pyproject.toml` (`license-files`, authors, URLs; needs setuptools >= 77), a README "License & credit" section.
- `doctor` gains an `attribution` check that only warns (never fails) when the copyright header or `__author__` of the
  running file was changed. It does not run in `check` or in hooks.

### Changed
- `--version` prints `aigate-lite <version> · by Hitarth Khatiwala · Apache-2.0 · <url>` (one line); the first token pair
  is unchanged. `--help` ends with the attribution line; `doctor` text, `explain` (rule list) and `setup` show it too.
- SARIF: `tool.driver` has `informationUri` and `organization`. JSON: new top-level `tool_info` object (the existing
  `tool` string is unchanged, so this is additive). The per-commit text report and `--format agent` are unchanged.
- Tests that compared `--version` output exactly now compare against `aigate.VERSION_LINE`.

## 0.2.1 — fix-up before merge

### Changed
- Hooks find Python in this order: `$AIGATE_PYTHON` (ignored for AI agents), the interpreter pinned at install, `python3`,
  `python`, `python3.14`..`python3.11`, `py -3.14`..`py -3.11`, `py -3`. The Windows Store alias stubs are still skipped.
- Vendored installs (`install --vendor`) now pin the interpreter too. The pin lives in the hook under `.git/hooks`, which is
  never committed; if the pinned interpreter is gone the hook rediscovers one and prints how to re-pin.
- Windows hooks now reuse the gate's bytecode like POSIX hooks do (one loader for every OS). The cache is
  `%LOCALAPPDATA%igate-lite\pycache`; there is no ACL check on Windows (write access to your profile already allows editing
  `.git/hooks`). It is never used when an AI agent runs the commit, never inside the repository or next to the script, and
  `sys.path` is no longer changed by the loader. `sys.pycache_prefix` is deliberately not set (see PROGRESS.md).
- `bench/bench.py --against <ref>` compares interleaved runs against a git ref (temporary worktree, at least 40 pairs).
- `docs/PERF.md` is now the interleaved comparison against `main`.

### Fixed
- `test_configured_command_runs` no longer fails when the Python path contains a space (the test now quotes the path).
- `re.split` with a positional `maxsplit` (DeprecationWarning on Python 3.13+) in range parsing.
- `AIGATE_PROVENANCE` spellings such as `Agent` are treated like `agent` by the hook's `AIGATE_PYTHON` check and the loader.
- Tests and snapshots no longer hardcode the version; `docs/RULES.md` no longer prints it.

### Not run / known limits
- macOS and the GitHub Actions workflow have never run. Tested by hand: Windows 11 and Ubuntu (WSL2) on Python 3.11-3.14.
- Windows direct runs (`python aigate_lite.py ...`, not via a hook) are about 11-13% slower to start than 0.1.x; hooks are faster.

## 0.2.0 — Phase 2: usability

### Behaviour changes
- Errors are one cause line plus a `fix:` line, without tracebacks (`--debug` or `AIGATE_DEBUG=1` shows them):
  not a repository, git missing, unresolvable ranges (empty repo, shallow CI clone, unknown ref), invalid TOML
  (with a Windows-path hint), unreachable registries (the specific reason), bad flags (`see: aigate-lite --help`),
  the interpreter guard and a missing vendored script. Any unexpected error exits 2 (the hook blocks) with a short
  "internal error" message. An empty side of `--range` (e.g. `HEAD~1..`) now means HEAD.
- **Text output is compact by default** (JSON, SARIF and github formats unchanged): a one-line header, findings
  grouped by file (most severe file first) with aligned `line  ACTION  rule  message` columns, each rule's fix
  hint once, at most 25 findings in hooks (`+N more — run: aigate-lite check`), the summary line as before and
  one final `next:` line. `-v` keeps the previous detailed view (now with the `next:` line instead of the
  "Fix the findings…" sentence); `-q` is unchanged. Symbols fall back to ASCII (`X FIX`, `->`, `-`) when the
  output cannot encode them, instead of printing `?`. Colour: `--color`, `NO_COLOR`, `FORCE_COLOR`, otherwise only
  on a terminal; long lines are cut to the terminal width only on a terminal. Before / after:

      aigate-lite 0.1.0 · staged changes · 1 file (+1 -0) · human · config: built-in defaults
        FIX   security.eval                a.py:1
              eval() runs code built at runtime
              → Avoid eval/exec; parse the input explicitly (ast.literal_eval, JSON.parse).
      ✖ FIX · risk 30/100 · 1 fix · 0.1s — commit stopped
        Fix the findings, or for a false positive: `aigate-lite explain <rule>` shows how to allow it. Bypass…

      aigate-lite 0.2.0 · staged · 1 file +1 −0 · human
      a.py
        1  FIX    security.eval  eval() runs code built at runtime
                  → Avoid eval/exec; parse the input explicitly (ast.literal_eval, JSON.parse).
      ✖ FIX · risk 30/100 · 1 fix · 0.1s — commit stopped
      next: fix it, or for this commit only (humans): AIGATE_ALLOW=security.eval git commit ...
- **Fingerprints** are 16 hex characters and no longer depend on line numbers (they use the enclosing function
  and the code, or the whole line for suppressions); identical findings in one file are numbered. `[[allow]]`
  entries with 0.1 fingerprints (12 characters) keep matching during 0.2.x, each for the first matching
  finding in its file; `check -v` and `doctor` show the new value. SARIF `aigateFingerprint/v1` now carries the
  0.1 value. Renaming a function or file changes the fingerprints of its findings.
- `aigate-lite init [--preset NAME] [--print] [--force]` detects languages, package managers, the test command
  and private registries from tracked files, and writes only `preset`, detected `[deps]` keys and a commented
  `[[commands]]` block (before: a fixed template with every key). `--force` keeps the old file as
  `.aigate/lite.toml.bak`.
- Hooks: a hook (vendored ones too, since 0.2.1) uses the interpreter pinned at install without probing, but if that
  path is gone it looks for python3 / python / python3.14..3.11 / `py -3.14`..`py -3.11` / `py -3` and prints one hint to re-run `install` (before: the
  hook failed). A candidate must run Python 3.11+ and print its version. When nothing qualifies the message
  lists every candidate with its version or error, the fix, and that the commit/push is blocked (it used to
  list only the names). Re-run `aigate-lite install` to get the new hooks.
- `check --all` reports the risk score but no longer escalates a Fix verdict to Block (the verdict is the
  strongest finding's action; JSON `escalated` is always false there). Staged, range and push checks still
  escalate at risk 60.
- `check --all` run by an AI agent uses the configuration committed in HEAD (before: built-in defaults,
  because the "base" of a full scan is the empty tree). Uncommitted config edits still never apply to agents.
- `security.shell` findings in Python files are fingerprinted by the call text instead of its line number,
  so the fingerprint survives edits above it. `[[allow]]` entries that used an old `security.shell`
  fingerprint no longer match until legacy fingerprints are supported (Phase 2 item 4).
- Installed-package metadata is read one distribution at a time: a broken distribution is skipped
  (before, it silently dropped every distribution after it); an unexpected error is no longer swallowed and
  reports `gate.error` (fail closed).

### Added
- CI: `.github/workflows/ci.yml` runs pyflakes, pytest and the self-scan on {ubuntu, macos, windows} × Python
  {3.11, 3.12, 3.13, 3.14}, with a non-blocking benchmark smoke on 3.12. Actions are pinned by commit SHA, the token is
  read-only, and dev tools are pinned in `requirements-dev.txt`.
- `check --format agent`: a short ASCII-only report for AI coding agents (`AIGATE verdict=… risk=… exit=…`, one
  `<ACTION> <rule> <path>:<line> <message> | fix: <hint>` line per finding, `MORE <n>` when capped at 50 block/fix
  and 20 warn lines, `END`). README: "Using with AI coding agents".
- `aigate-lite fix [--yes] [--only rule,...]`: removes staged debugger lines (`breakpoint()`, `pdb.set_trace()`,
  `debugger;` and a debugger import that is no longer used), un-focuses tests (`it.only(` → `it(`, `fit(` → `it(`)
  and unstages env/key files (`git rm --cached`, file kept on disk, anchored `.gitignore` line). Without `--yes` it
  only prints the diff. Refuses files with unstaged changes, symlinks and anything it cannot do exactly. Never run
  by hooks.
- `aigate-lite baseline [--include-secrets] [--prune]` writes `.aigate/baseline.json` (rule, path and
  fingerprint of each finding a full offline scan reports today; no code, messages or timestamps). Matching
  findings are hidden (`-v` shows them) and do not count. Secrets are never baselined unless
  `--include-secrets`. Outside `check --all` a baseline only covers findings on edited lines that existed
  before; new copies are reported. Refused for AI agents; agents read the baseline from the committed version.
- JSON: optional `legacy_fingerprint` per finding. SARIF: `partialFingerprints` gains `aigateFingerprint/v2`.
- Presets: `preset = "relaxed" | "balanced" | "strict"` (default balanced; new config key). Effective config
  = built-in defaults, then the preset, then your own settings. Table in docs/RULES.md (generated by
  `scripts/gen_docs.py`, which also lists every rule).
- `aigate-lite doctor [--offline] [--format text|json]`: checks git (2.13+), the repository, the Python the
  hooks will use, the hooks (and other hook managers, with the line to add), vendored-copy drift, config,
  unapproved commands, the cache, registry reachability (proxy, TLS/SSL_CERT_FILE advice) and AI-agent
  detection; exit 1 when something would make the hook fail.
- Hooks honour `AIGATE_PYTHON` (path to the interpreter to use; ignored with a note while an AI agent runs the
  commit, like `AIGATE_SKIP`). `install` prints `hook Python: <interpreter> (<version>): <why>`.
- `.aigate/lite.toml` for this repository: one `[[allow]]` per intentional finding in the tool's own source
  and test fixtures (exact rule, file and fingerprint each), so `check --all` on this repo has no fix/block.

### Fixed
- tests: `test_configured_command_runs` wrote a Windows interpreter path into a TOML basic string (`\U` is an
  invalid escape, so the config was rejected); it now uses a TOML literal string. It still fails on Windows
  when the interpreter path contains a space (see PROGRESS.md, BLOCKED).

### Not run / known limits
- CI matrix cells other than Windows/3.12 and Linux/3.12 (macOS, Python 3.11, 3.13, 3.14) were never executed; the
  workflow has not run on GitHub.
- `tests/test_gate.py::test_configured_command_runs` fails on Windows when the interpreter path contains a space
  (needs path quoting, which decision D5 does not allow); it passes on Linux.
- Hook start-up on Windows is about 13-15% slower than at phase start (a larger script is recompiled on every run);
  Windows bytecode reuse is not implemented.
- (0.2.0 only) Item 1 was partial; versioned candidates and vendored pinning arrive in 0.2.1.
- The version literal in existing tests (`test_bytecode_cache`, `test_cache`, `test_perf`) was bumped to 0.2.0.

## Unreleased (Phase 1 → 1.0)

### Behaviour changes
<!-- Every changed default or text-output format goes here. -->
No existing rule IDs, config keys, JSON schema (1) or exit codes changed; one rule added
(`commands.untrusted`, 66 rules in total) and one config key (`[gate] cache`). New: `--format sarif`,
`check --all`, `--cache`.
- **`[[commands]]` from a repository's config no longer run until approved** with `aigate-lite trust`
  (new subcommand; `--rev` approves a committed config). Until then each check adds one finding of the new
  rule `commands.untrusted` (warn, low severity; `[rules]` overrides do not apply to it, and the config
  reports any that try) and runs nothing; any change to the commands needs a new approval. A config
  given with `--config` on the command line is trusted as before.
- `{files}` in commands: on Windows paths are double-quoted for cmd.exe and paths containing `%` or `"` are
  left out; paths starting with `-` are passed as `./-…` on every OS.
- New, **off by default**: a per-file result cache (`results-v2.json` + `results.key`, both 0600, in the
  cache dir) that remembers which files the pure checks found clean. Turn it on with `--cache` or
  `[gate] cache = true` (a non-boolean value is reported as `gate.config_invalid` and leaves it off).
  `--no-cache` wins over both and, as before, also turns off the registry lookup cache. (An earlier Phase 1
  build had it on by default; it was made opt-in because the measured gain is small.)
- `examples/github-actions.yml` now runs the gate and its config from the base branch, pinned by SHA,
  and uploads SARIF; copies of the old example keep working but are not updated.
- Vendored hooks pick the first interpreter that really runs Python 3.11+ among `python3`, `python`,
  `py -3` (one extra interpreter start per hook run), and stop with a message if none does.
- On a non-UTF-8 stdout (e.g. a cp1252 pipe on Windows) unencodable characters in text/github output are
  printed as `?` instead of crashing.
- Hooks installed on Linux/macOS start the gate through a small loader (`python -P -c …`) that keeps one
  bytecode file of the gate in `<cache dir>/pycache` (directory 0700, owned by you; reused only when it
  matches the current source's hash) instead of recompiling it on every run. If the directory cannot be
  used it falls back silently to compiling, as before. Hooks installed on Windows are unchanged.
  Re-run `aigate-lite install` to get the faster hooks.

### Added
- `AIGATE_PROFILE=1` prints `aigate-profile: {"blobs_read": n, "git_calls": n}` to stderr on exit.
- `bench/bench.py`: deterministic benchmark (4 scenarios, 30 runs, median/p95, git-call and blob counters)
  with `--save` / `--compare` perf gates and `--markdown` (docs/PERF.md is generated by it).
- `--format sarif` (SARIF 2.1.0) for code-scanning uploads.
- `examples/github-actions.yml` rewritten (SHA-pinned actions, gate and config from the base branch,
  SARIF upload) and new `examples/gitlab-ci.yml`; README "Enforce it in CI".
- `check --all`: scan every tracked file in HEAD as if newly added (finds secrets in the root commit,
  which `--range` cannot); skips ignore paths and change-only rules; not used by hooks.

### Changed
- Start-up: argparse, urllib, gzip, concurrent.futures, configparser, importlib.metadata, hashlib, shutil,
  shlex and glob are imported only by the code that needs them; `from __future__ import annotations` dropped.
- Python import checks no longer scan installed packages, manifests or the whole file list unless a new
  import is neither stdlib, first-party, private nor a local module; installed packages are read from
  `RECORD`/`top_level.txt` instead of stat'ing every installed file (5.8 s → 0 on the bench machine for
  commits without third-party imports). Same findings.
- Fewer git processes: one `check-ignore` for all root `.env*` files (none when there are none), git dir
  from the first `rev-parse`, no `rev-parse <sha>^` per pushed commit, empty tree computed once on demand.

- Checkers are `Checker(name, languages, needs_network, run)` objects; a checker whose languages are not
  in the change is skipped (same findings). Extra checkers can be appended to `CHECKERS`.
- README: "First success in under 2 minutes"; speed claim replaced by the generated docs/PERF.md.
- `bench/bench.py` also reports `--no-cache` and `--cache` timings for scenarios A and C, a `startup-hook` row
  on POSIX (start-up the way hooks start the gate), and notes in docs/PERF.md why the gain over the v0.1.0
  baseline depends on the environment. docs/PERF.md and bench/latest.json regenerated from the final code.

### Fixed
- Test harness: subprocess output is decoded with the child's real stdout encoding (`errors="replace"`),
  so `test_text_output_survives_a_non_utf8_pipe` passes on Linux too (it decoded cp1252 output as UTF-8).
- The repository's own docs no longer quote a private-key header (`check --all` on this repo blocked on
  PROGRESS.md); `tests/test_repo_hygiene.py` keeps tracked docs free of `secrets.hardcoded` findings.
- Windows: a changed file named like `a&cmd&.py` could inject shell commands through `{files}` (POSIX
  quoting under cmd.exe).
- Windows: `install --force` / `uninstall` no longer fail with WinError 32 (file renamed while open).
- Windows: vendored hooks no longer run the Microsoft Store `python3` stub.
- Windows: the text report no longer crashes with UnicodeEncodeError on a cp1252 pipe.
- Non-vendored hooks single-quote absolute paths (spaces, quotes, `$`).

## 0.1.0
- Initial release: 65 rules, staged / range / push checks, JSON schema 1.
