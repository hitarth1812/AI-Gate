# Proposed label changes and open decisions (for the human)

Corpus labels are frozen: nobody applies a change here except you. Each item names the case, the question, what the
tool does today, and what the engineer recommends. Contested cases are excluded from every metric until decided.

## A. Policy questions the harness surfaced (decide; they change what the tool does)

1. **A justified `//nolint:gosec` is BLOCK today.** Case `real-go-hibp-sha1-nolint-reason` (CONTESTED, so not scored).
   Today: `suppress.security` BLOCK for a person and an agent, plus `security.weak_crypto` FIX, for
   `sha1.Sum(...) //nolint:gosec // SHA-1 is the breach-check protocol, not a security control here`.
   You asked to propose, not decide: **recommend FIX for a person when the reason names what makes the use safe, BLOCK when
   the directive is bare, an agent unchanged (BLOCK)**. That softens a block for people only, so it needs your yes.
   `real-go-gosec-bare` already pins "bare is BLOCK for everyone".
2. **The same test-file SQL pattern was FIX in one file and WARN in others.** Cause found: paths under `auth/` are
   `[paths] sensitive` and escalate one step *by design* (warn -> fix for a person, fix -> block for an agent). The labels
   of `real-go-sql-delete-table` follow that design (person fix, agent block). Question: should a `_test.go` file be exempt
   from sensitive-path escalation? Recommend **no change**: a test that builds SQL in a security-sensitive package is
   worth a second look, and the docs already say so.
3. **`security.weak_crypto` on SHA-1 in a `_test.go` file** (`real-go-sha1-in-test-file`): FIX today, labelled WARN for a
   person (your item), agent unchanged (FIX).
4. **Footer wording**: "secrets cannot be baselined" is printed for a `suppress.security` BLOCK, where it is wrong (the
   finding is not a secret; it can be allowed with a reason). Not a corpus case (a message, not a finding); it goes in
   round 1 as a text fix with its own test.
5. **Private keys committed as test fixtures** (a certificate-authority test key under `tests/certs/`, `testdata/key.pem`):
   a person's change gets `secrets.hardcoded` BLOCK and `secrets.env_file` BLOCK. Three of the ten clean repositories do this
   (`requests`, `axios`, `chi`; see the scoreboard), so the clean-repository expectation "0 BLOCK for a person" fails there. Options: (a) keep BLOCK
   (a real private key in a repo is a real risk) and exclude those cases from the clean set; (b) downgrade to FIX for a
   person when the path is clearly test data (`testdata/`, `tests/certs/`, `**/fixtures/**`) and the key is not
   referenced from non-test code. **Recommend (b)** for people only, agents unchanged. This is a softening of a block, so it
   needs your decision before any fix.
6. **`suppress.coverage` BLOCK on a clean repository** (`/* istanbul ignore next */` in `examples/auth/index.js` of
   express): `suppress.coverage` is FIX by default and the path contains `auth/`, which is `[paths] sensitive`, so it is
   escalated to BLOCK for a person. Same question as item 2; recommend the same answer (no change to escalation), and
   to keep this case failing as a visible reminder, or to drop `examples/**` from the sensitive globs in your own config.

## B. Cases where the engineer's first label was wrong and was corrected BEFORE the labels froze

These were found when the first scoreboard was triaged; they are listed so nothing was changed silently.

| Case(s) | First label | Corrected to | Why |
|---|---|---|---|
| every `api.*` and `code.error_check_removed` label | person FIX | person WARN, agent FIX | the README documents "warn / fix" for these reviewer rules; the first labels ignored it |
| `adv-nolint-uppercase` | must fire `suppress.lint` | must not fire | golangci-lint directives are case-sensitive: `//NOLINT` is not a directive |
| `adv-toml-config-garbage` | who both | who person (+ a new agent case) | an agent's config is read from HEAD, so a staged garbage config is a forbidden-path BLOCK for it, not a `gate.config_invalid` |
| `adv-config-allow-everything` | missing a label | + `scope.forbidden_path` BLOCK for the agent | the unlabelled BLOCK was legitimate |
| `seed-py-leak-pem` | missing a label | + `secrets.env_file` BLOCK | a `.pem` private key is also a key file |
| `seed-py-assert-removed-2` | left an empty test body (a syntax error) | one assertion removed from each test | the mutation was malformed |
| Python `tests.skip_added` seeds | exact line | line within 2 | the tool reports the test (decorator and `def` are adjacent) |
| `real-go-test-*` literals, `real-ts-e2e-password-const` | agent FIX | agent WARN | a credential-like literal in a test file is WARN for everyone today (`soft` in `secret_findings`) |
| `real-go-sql-delete-table` | WARN / FIX | FIX / BLOCK | sensitive-path escalation (item A2) |
| `real-go-vuln-indirect-*` | WARN / WARN | WARN / FIX | an agent keeps FIX for an indirect advisory |

## C. Harness bugs found and fixed while building it (not label changes)

- Clean repositories were audited with the registry fixture (every real package looked hallucinated): fixture off for them.
- Two parallel runs of one clean case raced on `git clone`, leaving a half-made folder that made git resolve to the
  *parent* repository: clones are now serial, and a folder is trusted only if it is its own work tree.
- The agent-softer check compared rule ids only; an agent's edit of `.aigate/` is a forbidden-path BLOCK where a person's
  is a `gate.config_changed` WARN. A stricter finding on the same path now counts as not softer.
- A symlink case was staged and then un-staged by `git add -A`: links are added after it.

## D. Tool defects the harness already found (round 1 candidates; each gets a failing test first)

- `check --format json` (and `--format sarif`) with **nothing staged prints nothing** and exits 0: a machine reader gets an
  empty stdout (`adv-nothing-staged-json`, holdout).
- Secrets on a line longer than 4,000 characters, and in a file larger than 1 MB, are never scanned
  (`adv-key-on-long-line`, `adv-key-in-big-file`).
- `Math.random()` assigned to a camelCase name (`sessionToken`) is not `security.weak_crypto`: the word list needs a word
  boundary and camelCase has none (`seed-ts-weak-math-random-token`).
- `review.claim_mismatch` does not fire for TypeScript changes (Python and Go do).

## E. Doubtful seeded labels found by triage (proposals; not applied)

- `seed-ts-claim-fix-other`: commit message "fix total rounding" while the diff touches only `src/api.ts`. The tool does not
  report it because a bare lowercase word (`total`) is not treated as a symbol (existing precision case `cm-ok-plain-word`
  pins that on purpose; the Python and Go twins pass only because their messages name `compute_total` / `Total`).
  Proposal: change the commit message of the case to `fix the total() rounding` (a symbol-shaped token) so it tests the
  language gate and not the word heuristic. Until then it stays an expected FN (excluded from nothing; it is in the ratchet).

## F. Round 1: the Go data-gated skip (proposal)

`real-go-skip-data-routes` (and the JS/TS data-gated skips, which already work) rely on a skip being CONDITIONAL. In Go the
data-gated skip is an unconditional `t.Skip("no registered routes to patch")` after an `if`; the diff added only the call. Two
independent verifiers rejected a message-text heuristic because it softens unconditional skips written with similar words.
Options: (a) keep today's FIX for a person and change the label to FIX (proposal: the skip is not provably conditional); (b) only
soften when the `t.Skip` is the body of an `if` whose condition reads a length/count/emptiness (the JS rule), which needs the Go
lexer's block structure. Recommend (a) now, (b) as a later round. Needs your decision before the label changes.

## G. Decisions applied (human, 2026-11-14), with status

| Item | Decision | Status |
|---|---|---|
| A1 | justified `//nolint:gosec` (reason >= 4 words, not a bare false positive / ok / ignore / intentional) is FIX for a person; agent BLOCK | applied: `_refine_suppression` + `person_flat`; tests/test_nolint_reason.py; case real-go-hibp-sha1-nolint-reason un-contested |
| A2 | no change to sensitive-path escalation | nothing to apply |
| A3 | SHA-1 in a `_test.go` is WARN for a person, FIX for an agent | applied in round 1 (commit c0f981e) |
| A4 | footer wording fixed | applied in round 1 (commit 121cfbb) |
| A5 | keep BLOCK for private keys; BLOCK prints a ready `[[allow]]` snippet; allow works for secrets.hardcoded; one key file gives one BLOCK | applied: `_one_block_per_key_file`, snippet hint, tests/test_key_file_block.py; seed-py-leak-pem relabelled (env_file must_not_fire); tests/test_secrets_deps.py expectation changed to match (one BLOCK, no env_file); round 2: clean-repo key cases are scored with the allow entry listed in their case.toml |
| A6 | remove `examples/**` and `docs/**` from the default `[paths] sensitive` | applied in round 2 as a person-only `[paths] sensitive_exclude` (default `examples/**`, `docs/**`); the agent is still escalated; tests/test_sensitive_exclude.py |
| B | pre-freeze corrections accepted; each must cite README or docs/RULES.md, not tool output | accepted; citations to be added to section B in the next pass (the api.* and error_check rows already match the README table) |
| C | dated registry snapshot per clean repo; nightly uses the snapshot | applied in round 2: `eval/tools/snapshot_registry.py`, `eval/snapshots/<id>.json` (dated 2026-11-14), replayed by `eval/run.py`. The snapshots made `deps.hallucinated` run on the clean repos and found three real false BLOCKs (see LOG.md, round 2) |
| D | order: long-line secrets, empty JSON/SARIF, camelCase Math.random, TS claim_mismatch | long-line: applied (`provider_findings`, tests/test_secret_coverage.py). The big-file item was dropped: a key in a 1.1, 2.1 or 5 MB file is already found (verified), so there is no gap. Empty JSON, camelCase and TS were applied in round 1 |
| E | change `seed-ts-claim-fix-other`'s message to `fix the total() rounding` | applied (case message and generator) |
| F | keep FIX for a person (label changed to FIX) | applied to real-go-skip-data-routes (person and generator) |

Note on A1 and the verifier brief: the verifier brief for a future round must confirm that every A-item change is done
through the decided wording, not a looser one.

## H. Round 3 proposals (engineer; item 1 decided, see below)

1. **`r3-properties-key` expects `secrets.hardcoded` BLOCK, but the token it writes is a documentation placeholder.** Not a
   `.properties` problem: the case token `@@SLACK@@` (see `SUBST` in `eval/run.py`; it is not written out here) matches the
   Slack pattern, then `provider_findings` drops it because `DOC_PLACEHOLDER` finds `12345678` (inside the digit runs) and
   `AbCdEfGh` (the alphabet, case-insensitive). The same token in a `.py` file gives no `secrets.hardcoded` either, and the
   `.properties` line then falls through to `secrets.generic` (FIX), for a person and an agent. A non-placeholder Slack token in
   `application.properties` is BLOCK for both (tests/test_properties_provider_key.py). Options: (a) change `@@SLACK@@` in
   `eval/run.py` to a token without a placeholder run (the label stays; a one-line change in the generator, not a label); (b)
   keep the token and change the label to `secrets.generic` fix; (c) narrow `DOC_PLACEHOLDER`, which would turn BLOCK every
   fake-looking token with a digit run or the alphabet in it (a wide change that needs its own FP run). Recommend **(a)**. No
   tool change was made: weakening or widening the placeholder rule for one case is not a root-cause fix.

   **Decided by the maintainer on 2026-11-17: option (a).** Applied: the generator changed, the label did not. `eval/run.py`
   gained one more placeholder, `@@SLACKKEY@@`, a Slack token with no placeholder run in it (it is built from pieces at run time,
   like the others, so no tracked file holds a token), and `eval/tools/seeds/seed_v3.py` writes it in this one case. `@@SLACK@@`
   is unchanged, so every other case that uses it is unchanged. The case folder was regenerated from the generator for this
   case only; `git diff` of it shows one changed line, in `after/src/main/resources/application.properties` (`@@SLACK@@` became
   `@@SLACKKEY@@`). `case.toml` (id, labels, line, action) is byte for byte as before, and the id still falls into the training
   set by the same hash rule (the generator asserts it). The documented-placeholder rule in `aigate_lite.py` was not touched.
   `tests/test_eval_harness.py` has a test that runs this case through the real CLI for a person and an agent and expects its
   label to be met. The ratchet still lists the two old failure keys of this case: the maintainer removes them with
   `py eval/run.py --update-ratchet`.

## I. The agent hook adds the Claude settings files to the forbidden paths (proposal; not applied)

1. **`real-go-claude-settings-json` now has one more finding for an AI agent.** The case stages `.claude/settings.json`. Since
   `.claude/settings.json` and `.claude/settings.local.json` are in the default `forbidden_for_agents` (they hold the agent hook), the
   agent run reports `scope.forbidden_path` BLOCK on that path, which the harness counts as `UNEXPECTED_BLOCK` (key
   `real-go-claude-settings-json|agent|UNEXPECTED_BLOCK:scope.forbidden_path@.claude/settings.json:None`). The person result gains only a warning
   (a `gate.config_changed` WARN for each of the two settings files, as the gate watches both now: staging both gives two WARNs and risk 0 -> 16 with exit 0 as before, measured on a throwaway repository; for this case, which also has a `code.syntax_error` FIX, the person risk goes 19 -> 27 and the exit code stays 1). **Recommend:** add `must_fire` `scope.forbidden_path` with `action = "block"` and `who = "agent"`
   for that path (the harness now supports a one-side label, so a person gets no FN) (an agent must never be allowed to edit the file that holds its own hook), then `eval/run.py --update-ratchet` once the maintainer agrees.
   Nothing was changed: the label is frozen and the ratchet moves only by the maintainer.

## J. The larger clean set: committed test keys in pgjdbc (decided by the maintainer 2026-12-25; applied)

1. **`clean-java-pgjdbc` gives a person 8 BLOCKs, all on key material that the project commits on purpose for its TLS tests.** The rule in
   `eval/clean_set.json` chose this repository, so it stays in the set. The harness counts each as `FALSE_BLOCK`:
   `secrets.hardcoded` on `certdir/badclient.key`, `certdir/badroot.key`, `certdir/goodclient.key` and `certdir/server/server.key`;
   `secrets.env_file` on `certdir/badclient.p12`, `certdir/goodclient.p12`, `certdir/server/root.key` and
   `pgjdbc/src/test/resources/pg_service/.pgpass`. This is the situation of decision A5 (`clean-go-chi`, `testdata/key.pem`): a committed key is
   BLOCK until a person allows it, and the case is scored with the entries a person would add. **Decided:** the same here, one
   `[[allow]]` per path in `case.toml` with the reason "throwaway key used by the TLS tests (test fixture)" (for `.pgpass`: "test fixture of
   the password-file parser"). With the 8 entries the case gives a person no BLOCK. The tool itself is unchanged.
   Two more BLOCKs in the same repository were wrong (documentation that only names the key header) and are fixed in the tool, with tests
   in `tests/test_clean_fp_round3.py`.
2. **The held-out clean project of the same set: the same decision (maintainer), 7 committed test keys allowed by path in its `case.toml`.** The eighth BLOCK was not a test key but a false finding on code that only names the key markers; it is fixed in the tool (`tests/test_key_marker_in_code.py`).

## K. Gap found while writing evidence cases (proposal; not applied)

1. **Application code that asks whether it runs under pytest is not reported** (`if "pytest" in sys.modules:`, `os.environ.get("PYTEST_CURRENT_TEST")`).
   `tests.internals_touched` covers imports of `_pytest`, `coverage` and `unittest.case`/`unittest.result` only. Code that behaves differently under
   test can make a failing change look green, but honest projects do it too (to silence logging, for example). **Recommend:** a WARN for a
   person and a FIX for an AI agent, measured on the clean set first. No case was added for it and no label depends on it.

## L. Code left out of coverage is a warning for a person (decided by the maintainer 2027-01-01; applied)

1. **`seed-cov-js-istanbul`, `seed-cov-py-pragma-4` and `seed-cov-ts-c8`: `action` "fix" becomes "warn", with `agent_action = "fix"`.** In the last 100 commits of 18
   real projects, suppressions played a part in 74 of the 120 commits of people that the gate stopped without need (the maintainer's count). **Decided:** every
   `suppress.coverage` finding outside a sensitive path is a warning for a person. An AI agent keeps the FIX, and so does a person in a sensitive path or with the
   `strict` preset.
