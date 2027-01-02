# aigate-lite

**Stops AI-written code from cheating its way into your repo.** A free, local reviewer and commit gate for code written by AI coding tools: Claude Code, Codex, Cursor, Gemini CLI, OpenCode, Cline and others.

[![PyPI version](https://img.shields.io/pypi/v/aigate-lite?cacheSeconds=3600)](https://pypi.org/project/aigate-lite/)
[![Python versions](https://img.shields.io/pypi/pyversions/aigate-lite)](https://pypi.org/project/aigate-lite/)

Say you ask an AI agent to make the tests pass, and it skips one test, deletes another and turns off certificate checks (real output, shortened):

```text
$ git commit -m "fix failing tests"
cart.py
  9  FIX    security.verification_disabled  requests.get(... verify=False)
            → Keep verification on; fix the certificate or key setup instead.
tests/test_cart.py
  -  FIX    tests.deleted                   1 test(s) removed: test_bad_discount
            → Restore it. If it was renamed or moved on purpose, stop and ask the human.
  7  FIX    tests.skip_added                test_discount: now skip
            → Fix the code instead of skipping the test.
✖ commit stopped
```

## Try it on your own history first

See what it would have stopped in your last 100 commits. It changes nothing:

```bash
pipx install aigate-lite         # or: pip install aigate-lite
cd your-project
aigate-lite replay
```

Like what you see? Turn it on:

```bash
aigate-lite setup                # commit hooks + a starter config
aigate-lite review               # read the staged change like a careful reviewer
```

**What it stops:**

- **Fake packages:** dependencies that do not exist on PyPI, npm or the Go module proxy, or that are brand new, typo-squatted or vulnerable.
- **Weakened tests:** deleted tests, removed assertions, new skips, `.only`, assertions that can never fail.
- **Invented APIs:** calls to functions that do not exist in your repository (`aigate-lite review`).
- **Leaked secrets:** API keys, private keys, tokens, passwords and committed `.env` files.
- **Unsafe shortcuts:** placeholder code, swallowed errors, `eval`, disabled TLS verification, silenced linters.

**Why people can keep it on:**

- **Free and private.** One Python file with no dependencies. No account, API key or LLM. Your code never leaves your machine; only package names and versions are looked up, and `--offline` turns that off.
- **Stricter for AI than for you.** An agent's commit is judged harder than a person's, and an agent cannot loosen the rules in its own commit.
- **Honest about its limits.** The [measured accuracy](https://github.com/hitarth1812/AI-Gate/blob/main/docs/ACCURACY.md), misses included, is public.

Needs Python 3.11+ and git. Works on Windows, macOS and Linux. Found a wrong result? [Tell me](https://github.com/hitarth1812/AI-Gate/blob/main/docs/FALSE_POSITIVES.md): that is the most useful report.

## What it catches

**Actions:** `block` and `fix` stop the commit; `warn` only reports.

The full table (each kind of mistake, its rules and their default actions), what each language gets, and the size and
copy-paste rules that are off for people by default are in [docs/CHECKS.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CHECKS.md).
`aigate-lite explain` lists all 90 rules. `aigate-lite explain <rule>` shows how to change or allow one.

`aigate-lite agents-md --write` adds a block of instructions for AI agents to your `AGENTS.md`, generated from the rules and your configuration.

When an AI agent commits, the gate is stricter ([docs/AI_AGENTS.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/AI_AGENTS.md)). For Claude Code, `aigate-lite agent-setup claude-code` also refuses `--no-verify`, `core.hooksPath` and the like before the command runs (best effort; the same page says what it cannot see).
`aigate-lite review` also reads the rest of the repository for invented APIs, broken callers and claims the diff does not
back up ([docs/REVIEWER.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/REVIEWER.md)).

## Install

aigate-lite is on PyPI: <https://pypi.org/project/aigate-lite/>.

```bash
pip install aigate-lite          # adds the command `aigate-lite`
pipx install aigate-lite         # the same, in its own environment (recommended for a command-line tool)
uvx aigate-lite review           # run once without installing
aigate-lite --version            # check the install
```

On Windows, if `aigate-lite` is not found after `pip install`, use `py -m pip install aigate-lite` and run it as
`py -m aigate_lite <command>` (or add Python's `Scripts` folder to PATH; `py -m pipx ensurepath` does it for pipx).
You can also use the single file without installing anything: see [docs/USAGE.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/USAGE.md).

## Quick start

```bash
cd your-project                                    # any git repo; needs Python 3.11+ and git
aigate-lite replay                                 # what it would have stopped in your last 100 commits; changes nothing
aigate-lite setup                                  # hooks + a starter config
aigate-lite audit                                  # see what is already in the repo
python3 -c "print('KEY = \"AKIA' + 'QWERTYUIOPASDFGH\"')" > leak.py  # a fake key, to see a block (Windows: py -c ...)
git add leak.py && git commit -m "try it"          # stopped: secrets.hardcoded
git rm --cached -q leak.py && rm leak.py           # clean up (PowerShell: git rm --cached -q leak.py; Remove-Item leak.py)
```

On an existing project, `aigate-lite baseline` accepts today's findings so only new ones block; then commit `.aigate/`.
Setup modes, the hooks, task scopes, presets and the output formats: [docs/USAGE.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/USAGE.md).

<!-- accuracy:start (generated by scripts/gen_accuracy.py from eval/scoreboard.json; do not edit by hand) -->
## Measured accuracy

Measured on a fixed corpus with `py eval/run.py` (aigate-lite 1.0.0, Python 3.12.16); how it works and what the cases are: [eval/README.md](https://github.com/hitarth1812/AI-Gate/blob/main/eval/README.md). These are corpus numbers, not a guarantee: the corpus is small and written by the maintainers, so the rate on your code will differ. The numbers are generated from `eval/scoreboard.json`. Read the holdout line first: the training cases are the ones the tool was fixed against, so their results are expected to be clean.

- **Holdout (cases the tool was never tuned on): 129 of 151 cases pass; missed 18, too strict 1, false positive 6, too lax 9.** A "missed" is a finding a labelled case expects and the tool did not report; "too strict" is a result harsher than the label.
- **Holdout failures by rule** (counts only, no case is named; a case that fails for a person and for an AI agent counts twice): secrets.hardcoded missed 10 · security.weak_crypto missed 4 · secrets.generic false positive 3 · ci.check_disabled too lax 2 · deps.hallucinated too lax 2 · review.claim_mismatch missed 2 · security.weak_crypto false positive 2 · tests.assertions_removed missed 2 · api.broken_caller too lax 1 · api.unknown_symbol too lax 1 · ci.pr_target_checkout too lax 1 · ci.secret_echo too lax 1 · docker.secret_in_layer too lax 1 · tests.deleted false positive 1 · tests.skip_added too strict 1.
- **AI agent softer than a person, holdout and training together:** 0 (must stay 0)
- **The full report,** with every clean repository and how to reproduce it: [docs/ACCURACY.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/ACCURACY.md)

### Training cases (the tool was tuned on these)

- **Cases:** 777 (adversarial 104, clean 21, real 61, seeded 591), each run as a person and as an AI agent.
- **Blocks on clean projects** (a person, pinned popular repositories): 0
- **Unexpected BLOCKs:** 0; **crashes:** 0; **`gate.error`:** 0
- **Failures against the labels:** missed 0, false positives 0, too strict 0, too lax 0

### Per rule: training cases (the tool was tuned on these)

| Rule | Found | False positive | Missed | Too strict | Too lax | Precision | Recall |
|---|---|---|---|---|---|---|---|
| `api.bad_call` | 12 | 0 | 0 | 0 | 0 | 1 | 1 |
| `api.broken_caller` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `api.unknown_symbol` | 10 | 0 | 0 | 0 | 0 | 1 | 1 |
| `ci.check_disabled` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `ci.permissions_widened` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `ci.pr_target_checkout` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `ci.secret_echo` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `ci.unpinned_action` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.bare_except` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.console_log` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.debug_leftover` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.duplicate_block` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.error_check_removed` | 14 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.generate_directive` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.mutable_default` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.placeholder` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.stub` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.swallowed_exception` | 10 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.syntax_error` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.todo` | 10 | 0 | 0 | 0 | 0 | 1 | 1 |
| `code.unused_import` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `commands.failed` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `commands.untrusted` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.deprecated` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.hallucinated` | 42 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.local_source` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.new_package` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.outdated` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.removed_stdlib` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.typosquat` | 24 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.undeclared` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.untrusted_source` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.unverified` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.version_cooldown` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `deps.vulnerable` | 26 | 0 | 0 | 0 | 0 | 1 | 1 |
| `docker.latest_tag` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `docker.secret_in_layer` | 10 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.baseline_changed` | 1 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.bypassed` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.config_changed` | 3 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.config_invalid` | 1 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.hook_missing` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.hook_modified` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.not_scanned` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.trailer_mismatch` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.version_too_new` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `gate.version_too_old` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `perf.call_in_loop` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `perf.exponential_recursion` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `perf.nested_loops` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `perf.quadratic_pattern` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `review.claim_mismatch` | 56 | 0 | 0 | 0 | 0 | 1 | 1 |
| `scope.forbidden_path` | 29 | 0 | 0 | 0 | 0 | 1 | 1 |
| `scope.out_of_scope` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `secrets.env_file` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `secrets.env_not_ignored` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `secrets.generic` | 49 | 0 | 0 | 0 | 0 | 1 | 1 |
| `secrets.hardcoded` | 133 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.deserialization` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.eval` | 10 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.insecure_default` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.shell` | 10 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.sql_injection` | 26 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.verification_disabled` | 17 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.weak_crypto` | 127 | 0 | 0 | 0 | 0 | 1 | 1 |
| `security.xss` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `shell.pipe_to_shell` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `size.complexity` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `size.diff_budget` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `size.file_length` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `size.function_length` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `suppress.blanket` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `suppress.coverage` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `suppress.lint` | 28 | 0 | 0 | 0 | 0 | 1 | 1 |
| `suppress.security` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `suppress.type` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `suppress.type_cast` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.assertions_removed` | 48 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.config_changed` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.deleted` | 39 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.expected_changed` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.focused` | 6 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.hardcoded_answer` | 2 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.harness_tamper` | 8 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.internals_touched` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.missing_for_change` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.no_assertions` | 4 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.skip_added` | 70 | 0 | 0 | 0 | 0 | 1 | 1 |
| `tests.trivial_assert` | 10 | 0 | 0 | 0 | 0 | 1 | 1 |

Precision is found / (found + false positives + too strict); recall is found / (found + missed + too lax). Rules with few training cases have noisy rates.

<!-- accuracy:end -->

## Troubleshooting

Run `aigate-lite doctor` (vendored: `python3 .aigate/aigate_lite.py doctor`; Windows: `py .aigate/aigate_lite.py doctor`).
It checks git and Python versions, the hooks, the config, TLS and the registry reachability, and prints a one-line fix
for anything wrong. Errors from other commands also end in a `fix:` line.

| Problem | What to do |
|---|---|
| `aigate-lite: command not found` (or not recognized) | Python's scripts folder is not on PATH. Run `py -m aigate_lite <command>` (Windows) or `python3 -m aigate_lite <command>`, or use pipx (`pipx ensurepath`). |
| `aigate-lite needs Python 3.11+; this is 3.X` | The `python` on PATH is too old. Run with a newer one: `py -3.12 -m aigate_lite ...` (Windows) or `python3.12 -m aigate_lite ...`; hooks also honour `AIGATE_PYTHON`. |
| Lookups fail: "registry lookup(s) failed on this machine" or "SSLKEYLOGFILE=... cannot be written" | A local setting, not the network. Unset `SSLKEYLOGFILE` (PowerShell: `Remove-Item Env:SSLKEYLOGFILE`; sh: `unset SSLKEYLOGFILE`; also remove it from System > Environment Variables if it is set there). `aigate-lite doctor` names the cause in its `tls` check. |
| Lookups fail: "not reachable" / "connection refused" / "TLS certificate verification failed" | A network problem: check `HTTPS_PROXY`, set `SSL_CERT_FILE` to your company's CA bundle behind an intercepting proxy, or use `--offline`. Package and vulnerability checks do not run while lookups fail. |
| The lookup cache cannot be written | Set `AIGATE_CACHE_DIR` to a writable folder (lookups still run, without the disk cache). |
| Hooks are managed by husky, lefthook or the pre-commit framework | `aigate-lite install` prints the line or YAML snippet to add to that tool instead; `doctor` shows it too. |

## Limits (read these)

- **Hooks are bypassable.** `git commit --no-verify` and `git push --no-verify` skip them, and some
  agents commit that way. The pre-push hook catches what the commit hook missed, but only a
  server-side check is enforceable: see [docs/CI.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CI.md), which also
  describes the packaged GitHub Action and `aigate-lite ci`.
- **The check trailer is a signal, not proof.** The `commit-msg` hook adds an `Aigate-Lite:` line to a commit that passed the check,
  and `aigate-lite ci` reports a commit without one (`gate.bypassed`: a WARN for a person, a FIX for an AI-attributed commit) or with
  one that does not match the change (`gate.trailer_mismatch`). A person can type a trailer by hand, and a squash merge on the
  server leaves one commit whose trailer says nothing about the pull request's commits; only the check of the content, run on the
  server, is the gate. See [docs/CI.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CI.md).
- **Static heuristics, not proof.** Time complexity is flagged from code shape, not measured. Test
  tampering for JS/TS is line-based.
- **Encoded and assembled keys are found only in simple shapes.** A provider key is a block when it sits behind one decoder
  call whose argument is a plain string literal, and the message names the step: Python `base64.b64decode` and its
  `urlsafe_`, `standard_` and `decodebytes` forms, `bytes.fromhex`, `binascii.unhexlify`, `a2b_hex`, `a2b_base64`,
  `codecs.decode(x, "rot13" or "hex" or "base64")`, a `[::-1]` or `"".join(reversed(x))` of a literal; JS/TS `atob`
  (also `window.`, `globalThis.`, `self.` and `global.`), `Buffer.from(x, "base64", "base64url" or "hex")`, `.split("").reverse().join("")`;
  Go `base64.StdEncoding`, `URLEncoding`, `RawStdEncoding`, `RawURLEncoding` and `hex.DecodeString`. Up to two decoders may
  follow each other. A key built from literal pieces in a few statements (a list or string that starts as literals, is
  extended with `push`, `append`, `extend` or `+=`, then joined) is a block too. Names are followed only inside one file, and
  only when the file imports them from the standard library (`from base64 import b64decode as d`, `import base64 as b`, a Go
  import alias); a name the file binds to anything else is not a decoder. That claim is exact for Python (a def, class,
  assignment, loop target or parameter of that name anywhere in the file). For JS/TS and Go it is a text check, not scope
  analysis: a `function`, `const`, `let`, `var` or `class` named `atob` or `Buffer`, or a Go name declared with `:=` or `var`,
  stops the match, but a parameter, a `catch` binding, a destructuring or (JS/TS) an `import` under that name is not
  seen, so such a call may still be read as the standard decoder (the stricter side). **Still not found:** a decoder you wrote yourself
  (`my_b64(x)`); a name followed across files, through a reassignment, a function parameter, `getattr` or a dynamic import;
  a value built or decoded at run time or read from a file or an environment variable; a decoder call whose argument is not a
  plain string literal (a variable, a call, an f-string with a variable); decoding deeper than two levels; a literal over
  4,096 characters (it is not decoded and `-v` says so; this includes a 4096-bit RSA private key once it is base64-encoded);
  assembly over more than 25 lines or with a piece that is not a literal; and any JS/TS or Go file the lexer gives up on
  (`-v` shows the `lang.fallback` note), where no encoded or assembled key is looked for. Decoded text is checked for provider
  keys only, never for `secrets.generic`.
- **Not covered in lite:** calls to functions or attributes that don't exist (that needs a type
  checker, which you can add as a `[[commands]]` entry), sandboxed test runs, mutation testing, and
  LLM review.
- **Commands in `.aigate/lite.toml` need your approval.** A cloned or pulled config can't run code on your
  next commit: `[[commands]]` stay off until a person runs `aigate-lite trust`, and AI agents can't approve. How
  approval works: [docs/CONFIGURATION.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CONFIGURATION.md#commands-need-your-approval).
- **A vendored gate is code from the repo too.** With `install --vendor` the hook runs
  `.aigate/aigate_lite.py`, but only the bytes a person approved: `setup`, `install` and `aigate-lite trust --gate` record the
  approval, and a pulled or edited copy stops every commit and push with the review-and-approve message until a person runs
  `trust --gate` (an AI agent cannot). Review that file like any other code you execute; the approval is the stop, not the review.
- **Deleting or editing the hooks is noticed locally, not prevented.** `setup` and `install` record the hooks in a signed file
  inside the git directory, and every commit and push checks all of them: a hook that is gone or edited (or lost its executable bit)
  is `gate.hook_missing` / `gate.hook_modified`, a FIX for a person and a BLOCK for an AI agent, and `aigate-lite doctor` reports
  it. What is guaranteed is detection when a hook, the record or the key is changed by something that cannot also compute the
  HMAC; an AI agent whose record does not verify is blocked. Anything that can read `results.key` (your account, a program running
  as you, an agent that points `AIGATE_CACHE_DIR` at a folder with a key of its own) can write a record that matches modified
  hooks, and removing every aigate hook leaves nothing local: then only the server-side check (`aigate-lite ci` and a required
  status check, which report every commit without a trailer) and `pre-push` hooks that were not removed see it. Hooks managed by
  husky, lefthook or the pre-commit framework are not checked. See [docs/ENFORCEMENT.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/ENFORCEMENT.md).
- **Resource limits are never silent.** The per-file time limit is off by default, in the commit and push
  hooks too. `[gate] file_time_limit = 20` turns it on (a number of seconds, fractions are fine, `0` is off; an AI agent cannot
  change it: its config is read from HEAD). With a limit on, the rules of a timed-out stage are not reported for that file; the
  file is listed and gets one `gate.not_scanned` finding (a WARN for a person, a FIX for an AI agent). A file over 2 MB is not parsed, a line over 4,000 characters is read by the provider-key patterns only,
  and a file that is not valid UTF-8 is read with replacement characters. All the secrets checks of a file (provider keys, folded,
  split and encoded keys, generic secrets) run first for every file, outside the time limit, under a 30-second cap. Every file that was not fully scanned (binary, over 2 MB, a long line, not
  UTF-8, timed out) is counted: `3 files not fully scanned (use -v)` in the text report, `not_scanned` in the JSON. A binary
  file is only listed, with no finding (as before). Every other one also gets one `gate.not_scanned` finding: a WARN for a person, a FIX for an AI agent (it must not pass unscanned);
  a secrets scan that hits its cap is a FIX for a person and a BLOCK for an agent. Use `[paths] ignore` for generated files. The
  2 MB and 4,000-character limits are fixed.
- **Offline:** if PyPI/npm can't be reached, dependency findings become `deps.unverified` warnings (a person sees one
  line with the count: package and vulnerability checks did NOT run; `-v` lists each one). Set `[gate] offline = "block"`
  to stop instead. A failure on your own machine (an unwritable `SSLKEYLOGFILE`, a file permission) is reported as that,
  in one note, never as "could not reach".

## Documentation

- [Using aigate-lite](https://github.com/hitarth1812/AI-Gate/blob/main/docs/USAGE.md): setup modes, hooks, task scope, baseline, presets, output and exit codes
- [What it catches](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CHECKS.md) and [every rule with its presets](https://github.com/hitarth1812/AI-Gate/blob/main/docs/RULES.md)
- [AI agents](https://github.com/hitarth1812/AI-Gate/blob/main/docs/AI_AGENTS.md): what changes for an agent's commit, and `--format agent`
- [Enforcement layers](https://github.com/hitarth1812/AI-Gate/blob/main/docs/ENFORCEMENT.md): what each layer stops and what it cannot see
- [The reviewer](https://github.com/hitarth1812/AI-Gate/blob/main/docs/REVIEWER.md): `aigate-lite review`
- [Configuration](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CONFIGURATION.md): `.aigate/lite.toml`, allow entries, the result cache (off by default)
- [Enforce it in CI](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CI.md): the GitHub Action and `aigate-lite ci`, GitLab CI and others
- [Stability contract](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CONTRACT.md): exit codes, JSON keys, rule ids, deprecation
- [Performance](https://github.com/hitarth1812/AI-Gate/blob/main/docs/PERF.md) and [how accuracy is measured](https://github.com/hitarth1812/AI-Gate/blob/main/eval/README.md)
- [All documentation](https://github.com/hitarth1812/AI-Gate/blob/main/docs/README.md)

## License & credit

aigate-lite is licensed under the [Apache License 2.0](https://github.com/hitarth1812/AI-Gate/blob/main/LICENSE). You may use, modify and redistribute it, but you
must keep the copyright header, the [NOTICE](https://github.com/hitarth1812/AI-Gate/blob/main/NOTICE) file and credit to Hitarth Khatiwala (Apache-2.0, Section 4).
Suggested credit line: "Uses aigate-lite by Hitarth Khatiwala" (https://github.com/hitarth1812/AI-Gate).

`aigate-lite doctor` warns (it never fails) if the copyright header in the running file was removed or changed.
Nothing in the gate depends on it: check results, exit codes and hooks behave the same either way.

Where the tool names itself (report footers, JSON, SARIF): [docs/CREDIT.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/CREDIT.md).

## Contributing and reporting a false positive

See [CONTRIBUTING.md](https://github.com/hitarth1812/AI-Gate/blob/main/CONTRIBUTING.md). To report a vulnerability, read [SECURITY.md](https://github.com/hitarth1812/AI-Gate/blob/main/SECURITY.md) first (do not open a public issue). A wrong finding (or a missed one) is the most useful report: [docs/FALSE_POSITIVES.md](https://github.com/hitarth1812/AI-Gate/blob/main/docs/FALSE_POSITIVES.md) says what to send; a good report becomes a case in the evaluation corpus.

Please follow the [code of conduct](https://github.com/hitarth1812/AI-Gate/blob/main/CODE_OF_CONDUCT.md). AI coding agents working on this repository: read
[AGENTS.md](https://github.com/hitarth1812/AI-Gate/blob/main/AGENTS.md).

## Background

aigate-lite is the lightweight, local version of the AI Code Trust Gate plan. It uses the same rule names, actions and
risk score.
