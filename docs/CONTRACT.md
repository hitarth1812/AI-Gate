# The contract: what stays stable

This page says what you can depend on when you run aigate-lite from a script, a CI job or an agent. Everything here is tested
(`tests/test_json_contract.py`, `tests/test_output.py`, `tests/test_agent_format.py`, `tests/test_ci.py`,
`tests/test_ci_command.py`, `tests/test_action.py`).

## Exit codes

| Code | Meaning |
|---|---|
| `0` | pass, or only warnings (the commit may go in) |
| `1` | at least one FIX or BLOCK (the commit is stopped), including a `gate.error` finding |
| `2` | usage error, git error, or an internal error. An internal error is one line, `aigate-lite: internal error (Class: message)`, never a traceback; add `--debug` for the traceback |

An internal error never passes silently. A check that fails becomes a `gate.error` finding: a BLOCK by default; `[gate]
fail_closed = false` softens it to a warning for a person only, and it stays a BLOCK for an AI agent whatever the config says.

## `aigate-lite agent-hook claude-code`

The hook for Claude Code's `PreToolUse` event (see [AI_AGENTS.md](AI_AGENTS.md)). Its protocol is its own:

| Code | Meaning |
|---|---|
| `0` | nothing to refuse. Standard output is always empty: it never answers "allow", so it never approves a tool call |
| `2` | refuse: standard error holds `aigate-lite agent-hook: refused (<id>): <sentence>`, `  command: <up to 200 ASCII characters>` and `  fix: <line>` (ids `bypass-flag`, `hooks-path`, `hook-env`, `agent-env`, `protected-path`, `gate-command`, `plumbing`, `split-commit`, `too-deep`, `too-complex`, `undecodable`, `bad-payload`, `too-large`), or `aigate-lite agent-hook: internal error (<Class>); this call is blocked to be safe` |

It never exits 1, because Claude Code treats 1 as a non-blocking error. It is a best-effort early refusal layer and not a security boundary (a lexer, not a shell); the guarantees come from the git hooks, pre-push, hook integrity and `ci`. It adds no rule id and no finding; the ids above are
stable names for the refusal reasons. A command of more than 2000 parts (separators and substitutions; the text a nested shell, `-EncodedCommand` or `eval` runs counts too, in total) is not read: it is refused as `too-complex` when it mentions git's hooks, a commit, a push, the gate or a protected path, and passes when it does not. A payload over 16 MiB, malformed JSON or a non-UTF-8 payload is refused only if a commit,
push or protected path is in it. A plain `git commit` is judged as an AI agent whoever runs the hook. `agent-setup` writes
`.claude/settings.local.json` and exits 0; it exits 1 when it refuses (it was run by an AI agent, the existing settings file is not valid JSON or has a shape it cannot add to without loss, or the hook command fails its self-test) and leaves the file unchanged; 2 is a usage error (an unknown agent, not in a repository). It is tested by
`tests/test_agent_hook.py`, `tests/test_agent_hook_flow.py` and `tests/test_agent_setup.py`.

## `aigate-lite ci`

`ci` is `check --range` for a CI job, with the same formats (`text`, `json`, `github`, `sarif`, `agent`) and the same exit
codes: `0` pass or warnings only, `1` fix or block, `2` for anything that stops it from judging the change. Exit `2` is
never a pass: no range source, a base commit that is not in the clone (a shallow checkout), no common history between
the base and the head, a shallow cut that hides part of the range, an empty range from a CI variable (`the range is empty: is the
checkout the base branch?`; an explicit `--range` that is empty exits `0` with a note on stderr), an event file that cannot be
read (`cannot read the event file`), an unknown option (`ci` has no `--config` and no `--no-commands`), an internal error. Each prints one
`aigate-lite: ...` line with a `fix:` line (the usual one is `fetch-depth: 0` / `GIT_DEPTH: 0`).

- **One source line**, before the report in `--format text`, on stderr for every other format (so stdout stays one clean
  document):

  ```
  aigate-lite 0.9.0 · range origin/main..HEAD (from GITHUB_BASE_REF) · 6 files +88 −3 · agent trailer on 2 of 3 commits
  ```

  The text after `range` is the range; `(from ...)` is `--range`, `GITHUB_BASE_REF`, `GITHUB_EVENT_PATH` (a push or merge-queue
  event: its two commits), `CI_MERGE_REQUEST_DIFF_BASE_SHA` or `CI_MERGE_REQUEST_TARGET_BRANCH_NAME`, in that order of
  preference after an explicit `--range`. The last part is `no agent trailer in N commits` when no commit carries an AI
  trailer. The words and the order are stable; the numbers are the change's.
- **Config and baseline come from the left end of the range, for everyone.** `.aigate/lite.toml` and `.aigate/baseline.json` as
  committed at the left end (the base branch's tip, not the merge base) are the only ones read, for a person and for an AI agent; the change's own copies are ignored
  (a note says so when it edits them). `[[commands]]` never run; one note says so when the base config has any.
- **Who is judged:** a range with any AI-attributed commit, an AI agent's environment, and `--strict` are judged by the AI
  agent rules (see [AI_AGENTS.md](AI_AGENTS.md)); a range of person commits only is judged by the person rules.
- **`$GITHUB_OUTPUT`**: when set, `ci` appends three lines: `verdict=pass|warn|fix|block`, `risk=<0 to 100>`, `findings=<n>`
  (findings that count; allowed ones are not). Nothing is written when `ci` exits 2. A file that cannot be written is a
  one-line note on stderr and does not change the exit code.

## The check trailer

When the commit-msg hook is installed (`aigate-lite setup` or `install`), a commit that passed `check --staged` gets one
trailer line. The grammar of version 1:

```
Aigate-Lite: <version> <pass|warn> <human|agent|agent=NAME> sha256:<32 hex>[,<32 hex>]
```

- `<version>` is the aigate-lite version that stamped it. It is informational and is not part of the hash.
- `pass` or `warn` is the verdict of the check. A commit that was stopped (`fix`, `block`) gets no trailer.
- `human`, `agent` or `agent=NAME` is who the check judged the commit as; `NAME` matches `[a-z][a-z0-9-]{0,31}`.
- The hash is the first 32 hex digits of `sha256("aigate-lite trailer v1" NUL <config blob id> NUL <change id>)`. The config blob
  is the git blob id of `.aigate/lite.toml` as the check read it (`none` when there is none). The change id is the sha256 of the
  sorted per-file digests of the staged diff, made with fixed git options (`-p --no-color --no-ext-diff --no-textconv
  --no-renames --full-index --text -U0 --inter-hunk-context=0 --diff-algorithm=myers --no-indent-heuristic
  --ignore-submodules=none --submodule=short`), with the hunk positions and blob ids left out, so the same change gives the same id
  after a rebase onto a different base. An amend gives two comma-separated hashes (the change against the commit being amended and
  against its parent).
- A line that does not fit the grammar, or has a label this version does not know, is reported as `gate.trailer_mismatch` ("cannot
  be checked by this version"); it is never read as a pass.

A trailer is **a signal, not proof**: a person can type one. `aigate-lite ci` recomputes the hash from the commit and the config file of its first parent and reports a commit with no trailer as `gate.bypassed` and a commit whose trailer does not match as
`gate.trailer_mismatch`. Both are a WARN for a person and a FIX for an AI-attributed commit (and under `--strict`); both can be
changed with a `[rules]` entry, and neither is ever accepted by a baseline. Merge commits are exempt, and so is a squash commit
that carries two or more well-formed trailers (`[gate] trailer_exempt`). `[gate] trailer = false` turns the trailer off.

The marker that links the check to the commit-msg hook is `<git dir>/aigate/trailer.json` (one per worktree). It is valid for one
commit: it names the HEAD commit and a digest of the staged entries the check saw (so staging anything else makes it stale), expires after 24 hours, and is deleted by the next
`check --staged` and by the hook. Content findings are the same with the trailer on or off, and with the hook installed or not,
with one exception that only makes things stricter: a trailer (or a commit message) that says `agent` makes `ci` and the hook judge
that commit by the agent rules, and a trailer can never make a commit be judged more softly.

With `--format json`, `summary.trailers` (only for `ci`) holds the counts: `commits`, `valid`, `bypassed`, `mismatch`, `exempt`
and the split by who (`bypassed_by`, `exempt_by`).

## `--format json`

One JSON document on stdout, always valid, also when nothing is staged (an empty pass report). The layout version is
`schema_version` (an integer, currently `1`; the older key `schema` carries the same value and is kept so nothing that reads it
breaks). Existing keys are never removed or retyped within a `schema_version`; new keys may be added, so read the keys you use and
ignore the rest. A change that removes or retypes a key gets a new `schema_version` and a CHANGELOG entry under "Changed".

Top-level keys of `check` and `audit`: `tool`, `version`, `schema`, `schema_version`, `author`, `url`, `label`, `tool_info`,
`provenance`, `config`, `verdict` (`pass | warn | fix | block`), `escalated`, `risk`, `exit_code`, `stats`, `notes`, `not_scanned`,
`findings`.
`not_scanned` is a list of `{"path": ..., "reason": ...}`, sorted by path then reason, one entry per file that was not fully
scanned (an empty list when every file was). `reason` is one of `binary`, `oversize` (over 1 MB, not parsed), `long_line` (a line over
4,000 characters: only the provider-key patterns read it), `undecodable` (not valid UTF-8) and `timed_out` (the per-file time limit,
or the cap of the secrets checks, was reached). A file that is ignored by `[paths] ignore` or is a lockfile is not listed. A binary file is listed without a finding
(for a person and for an AI agent). Every other reason also has one `gate.not_scanned` finding for the file (a WARN for a person, a FIX for an AI agent; for
`timed_out` after the secrets checks hit their cap: a FIX for a person and a BLOCK for an agent). `--format sarif` carries the same
list as `runs[0].properties.notScanned` (only when it is not empty); the `--format github` last line and the text report print its count.
Each finding has `rule`, `action`, `severity`, `confidence`, `path`, `line`, `message`, `hint`, `fingerprint`, `legacy_fingerprint`,
`sensitive_path` and `allowed`.
`review --format json` has its own document with `kind: "review"` and the same `schema` / `schema_version` fields.
`--format sarif` is SARIF 2.1.0. `--format agent` is the line format documented in [AI_AGENTS.md](AI_AGENTS.md); its first line and `END` are the
contract, the `TOOL` line is informational.

## Rule ids

Rule ids (`secrets.hardcoded`, `deps.hallucinated`, ...) are frozen: a rule may be added, but is never renamed or removed without the
deprecation cycle below. `tests/test_json_contract.py` lists the ids of the 0.5.2 release and fails if one disappears. A rule's
default action can change in a minor release and is then listed in the CHANGELOG under "Changed".

## Hook integrity

`gate.hook_missing` and `gate.hook_modified` are reported by `check --staged` and `check --push` (never by `ci`, `--range` or `--all`)
with the path `(hook pre-commit)`, `(hook pre-push)`, `(hook commit-msg)` or `(hook record)`. Their action is FIX for a person and
BLOCK for an AI agent; `[rules]` cannot change them, `[[allow]]` is ignored for an agent, and a baseline never accepts them. The
record is `<git common dir>/aigate/installed` (version 1: text, at most 8 KB, LF line endings, first line `aigate-lite installed v1`,
last line `mac <hex>`, an HMAC-SHA256 of everything before it under the result cache's key); its format may change in a minor
release, and an older reader reports a record it cannot parse as gone. A vendored hook passes its approvals to the loader as
`--aigate-pin "<sha256>:<version> ..." --aigate-record <path of the record>`; a script whose sha256 (CRLF read as LF) is not listed is not run, and for an AI agent neither is one that the signed record does not list (exit 1, or 0 with a
person's `AIGATE_SKIP=1`). `aigate-lite trust --gate` approves the vendored gate; `trust` and `trust --gate` refuse for an AI agent
found by a built-in variable or by `[provenance] agent_env` (exit 1), like `setup`, `install` and `unvendor`. The hooks set
`AIGATE_HOOK_DIR` (the folder they run from; a different one from the record's is `(hooks dir)`) and `AIGATE_HOOK_AGENT=1` (an agent
the hook knows) for the gate; both are only read.

## Versioning (SemVer statement)

aigate-lite follows [Semantic Versioning](https://semver.org). While the major version is `0`:

- a patch release (`0.5.x`) fixes bugs and adds detections or documentation; it may make an existing check stricter or quieter when
  the CHANGELOG says so (a detection gain or a labelled false positive);
- a minor release (`0.x.0`) may change defaults and behaviour you can see, always listed in the CHANGELOG;
- from `1.0.0` on, anything that breaks the contract on this page needs a major release.

## Deprecation policy

A rule id, a config key, a JSON key or a command that is going away is first marked "Deprecated" in the CHANGELOG and, where it
can be done, answered with a one-line notice when it is used. It keeps working for at least two minor releases before it is
removed, and its removal is listed under "Removed". Security fixes are the exception: they may change behaviour at once.
