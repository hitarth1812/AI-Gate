# What it catches

The categories of mistakes, the default action of each rule, and what each language gets. Every rule, with its preset
settings, is in [RULES.md](RULES.md) (generated from the code).

**Actions:** `block` and `fix` stop the commit; `warn` only reports.

| Mistake | Rules (default action) |
|---|---|
| Exposed secrets | `secrets.hardcoded`: provider keys and private keys (block), also, in simple shapes, when the literal is decoded (base64, hex, rot13, reversed) or joined from literal pieces first; the message names the step (what is not found: see Limits in the README). `secrets.env_file`: `.env`, key and credential files (block). `secrets.generic`: credential-like literals and JWTs (fix). `secrets.env_not_ignored` (warn). |
| Hallucinated or risky packages | `deps.hallucinated`: package or version not on PyPI/npm, in a manifest or an import (block). `deps.untrusted_source`: git/URL deps, custom indexes, odd lockfile URLs (block). `deps.new_package`: first release under 30 days (fix). `deps.version_cooldown`: version under 5 days (fix), with security bumps exempt. `deps.vulnerable`: OSV advisories for the pinned version (fix). `deps.undeclared` (fix). `deps.removed_stdlib`, e.g. `distutils` or `cgi` (fix). `deps.typosquat`, `deps.outdated` and `deps.deprecated` (warn). |
| Weakened tests | Assertions or cases removed, or an exact assertion turned into one almost any result passes (warn for a person), skip/xfail added, tests deleted (renames are detected), `.only` focus, trivial asserts, test-config narrowing (all fix). `sitecustomize.py`, `.pth` files and `pytest11` entry points (block). Result-changing pytest hooks (fix). Expected values changed alongside source (warn). |
| Placeholder or unsafe code | `... rest of the code` comments, `...` bodies, swallowed exceptions, debugger leftovers, syntax errors (fix). `eval`/`exec`, `shell=True`, pickle and unsafe YAML, SQL built with f-strings, `verify=False` (fix). Debug mode, wildcard CORS, weak crypto, raw HTML (warn). |
| Silenced checkers | `# nosec`, `# type: ignore`, `@ts-ignore`, `# pragma: no cover`, whole-file disables (fix). `# noqa`, `eslint-disable-line` (warn). In `[paths] sensitive` these are one step stricter. |
| Bloat and time complexity | Long or complex functions, long files, big diffs, duplicated blocks, unused imports (warn). Loops nested 3 or more deep, nested loops over the same list, `x in list` / `.pop(0)` / sorting inside loops, network or DB calls inside loops, branching recursion without a cache (warn). |
| Scope creep | `scope.forbidden_path` (block). `scope.out_of_scope` against a declared task scope (fix). `gate.config_changed` (warn). `gate.baseline_changed` (warn): the change adds baseline entries; they do not apply to that change. |
| Checks switched off or opened up in CI files, Dockerfiles and scripts (**experimental**) | `ci.check_disabled`, `ci.secret_echo`, `ci.pr_target_checkout`, `docker.secret_in_layer` (fix). `ci.unpinned_action`, `ci.permissions_widened`, `shell.pipe_to_shell`, `docker.latest_tag` (warn). See below. |

`aigate-lite explain` lists all 89 rules. `aigate-lite explain <rule>` shows how to change or allow one.

**Language coverage.** Python gets every check, using its AST. Go and JavaScript/TypeScript are read with a lexer
(strings and comments are never mistaken for code) and get secrets, dependencies, tests, suppressions,
placeholders, function length, complexity and loop nesting (estimated from brace structure, not parsed), duplicated
blocks, and the reviewer rules of [REVIEWER.md](REVIEWER.md) (each rule says which languages it covers). Unused imports and the
quadratic-pattern, call-in-loop and exponential-recursion checks are Python-only, and so are `tests.no_assertions` and
`tests.expected_changed`. `code.duplicate_block` compares the files of one change with each other, not with the rest of the
repository. Other languages get secrets,
placeholders, TODOs and suppressions.

**Text inside a string is not code.** In Python, JavaScript/TypeScript (`.js` `.mjs` `.cjs` `.ts`) and Go the rules `code.todo`,
`security.weak_crypto`, `suppress.lint`, `suppress.type` and `secrets.generic` ignore the contents of a string: quotes, template
literals and Go raw strings (backquotes), including a string that holds `// TODO`, `sha1(password)`, `// eslint-disable-line` or
`password = "..."`. What still counts: a provider key or a connection-string password inside a string (they are where real secrets
live), a credential assigned in code (`password = "..."`, `{ "password": "..." }`), a quoted key and its value inside a string (a JSON
body such as `{"token":"..."}` in a raw string), and a weak algorithm named as an argument (`createHash("md5")`, `{ digest: "sha1" }`).
A person and an AI agent get the same answer. Limits:
- Files that contain JSX keep the plain line reading (the same as 0.6.1): every `.jsx` and `.tsx` file, and any other JS/TS file whose
  text holds a closing tag (`</p>`), a self-closing tag (`/>`), a fragment (`<>`) or `<!--`. JSX text can confuse a string reader: the
  apostrophe in `<p>Don't</p>` can pair with a quote later on the line. There, words inside a string still count for
  `security.weak_crypto` and `secrets.generic`. The check looks at the raw text, so a file with HTML in a string (`"</div>"`) is read
  plainly too. `.vue` and `.svelte` files are unchanged (no string reading).
- After a quote that is never closed on its line, a quote that follows a name or a closing bracket with nothing between (`Don't`), a
  closed "string" that holds code (`'a; const h = f(x); b'`), a division sign that could instead open a regular expression holding a
  quote, or a regular expression that is more likely a division (after a variable named `p`, after `>` or a non-null `!`), the rest of
  the file counts as code. A file the lexer cannot read at all (an unclosed template literal or block comment) counts as code
  throughout. These fallbacks only ever add findings. The string reader remains a heuristic for source that is not valid code.
- A line over 2,000 characters (a minified bundle) is not read for weak crypto, and one between 2,000 and 4,000 characters is judged as
  code for `secrets.generic`.

**Rust, Java and Kotlin dependencies (experimental, off by default).** Switch them on with
`[deps] ecosystems = ["pypi", "npm", "go", "crates", "maven"]`. The `deps.*` rules then also read:
- **Rust:** every dependency table of `Cargo.toml`, against the crates.io index. An exact version (`=1.2.3`) or the one `Cargo.lock` holds is
  checked for advisories. A near miss of a popular name is reported only when the crate is less than a year old, because the index has
  no download counts.
- **Java and Kotlin:** `pom.xml` (with properties, also from a parent in the repository), `build.gradle`, `build.gradle.kts` and version
  catalogs (`*.versions.toml`), against Maven Central. Central's index has no publication times, so there are no age rules.
- A person gets a FIX at most, and every finding is marked `[experimental]`.
- **Set `[deps] private` first if you have internal packages:** a lookup sends the name to the public registry. Patterns match a crate, a
  Maven group (`com.acme.*`) or `group:artifact`.
- When a build uses another Maven repository, an unknown name is `deps.unverified`: it may live there. A `pom.xml` with a document type
  (`<!DOCTYPE`) is not read and gets `gate.not_scanned`.
- Not covered: transitive dependencies, `use` and `import` lines, Gradle plugins by id, and Gradle code that computes a coordinate.

**Queries and tokens put together in steps.** `security.sql_injection` also follows a query that is built in a variable and run by name in the
same function (`q = "SELECT ..." + name`, then `cur.execute(q)`), in Python, JavaScript, TypeScript and Go. Constants, numbers and lists of
`?` or `%s` marks are fine. In a test file this is a warning for a person. A query that another function builds is not followed.
`security.weak_crypto` reports MD5 and SHA-1 in a function or variable named for a password (`hash_password`, `passwordHash`), a token or key put
together over several lines from a weak random source, and broken ciphers (DES, RC4, any cipher in ECB mode), in Python, JavaScript, TypeScript, Go, Java and
Kotlin. For a person, `usedforsecurity=False`, a pause (`sleep(random...)`) and a lookup in a list of leaked passwords are fine. It also reports `random`, `Math.random()` and `math/rand` in a function that is named for making a secret (`make_otp`,
`newSessionToken`), not in one that picks or samples tokens.

**Tests that moved.** `tests.deleted` and `tests.assertions_removed` look at the whole change. For a person a test is not lost when it was renamed with
most of its body, moved to another changed file, merged into a table (`parametrize`, `it.each`, `t.Run`), or removed together with the function or file
it tests. An AI agent gets the finding in each of these cases. For both, an assertion after a `return`, under `if False:` or in a `try` that ignores the
failure does not count, and neither does a removed row of a Go table or of a named `parametrize` list. Java test classes (`@Test`, `assertEquals`, `assertThat`) are
counted too.

A table test in JavaScript and TypeScript (`it.each`, `test.each`, `it.for`) counts as one test, however many rows it has. Removed rows are not reported.

**Milder for a person, a FIX for an AI agent.** A skip that depends on a condition is a warning: `skipif`, an `xfail` whose condition is not a constant, and a
`pytest.skip()` in the test under an `if` or in an `except` handler for a specific error. When any other skip on the test is unconditional, or the reason says flaky,
broken or TODO, it is a FIX. `.catch(() => {})` on a promise whose result nobody uses is a warning. `verify=False` in a call of a function of the same file is fine when
that function only decides something with `verify` and never hands it on.

**Names that look like credentials.** For a person, `secrets.generic` is information only when the variable or the value says that it is something else: a header name, a
selector, a file, a translation key, the name of a secret, a reference to a secret store. A random-looking value counts whatever the variable is called.

**CI files, Dockerfiles and scripts.** Eight rules, all experimental, read `.github/workflows/*.yml`, `.gitlab-ci.yml`, Dockerfiles and
`*.sh`, `*.bash` and `*.ps1` files. The level of each, now and once it is stable, is in
[RULES.md](RULES.md#experimental-rules-today). `check` looks at added lines only; `audit` reads the whole file.
- `ci.check_disabled`: `continue-on-error: true`, `if: false` or `allow_failure: true` on a step or job that runs tests or a linter,
  and `|| true` after a test command. An optional upload step and `grep ... || true` are not reported.
- `ci.secret_echo`: a secret written with `echo`, `printf`, `cat` or `printenv`, by its `${{ secrets.X }}` expression, by a variable that `env:`
  sets from one, or by a name such as `DEPLOY_TOKEN`; also when it is only piped through `base64`, `rev` and the like, which the log
  mask does not cover. Piping it to another program or into a file is not reported.
- `docker.secret_in_layer`: a literal in `ENV`, `ARG` or `RUN`, an environment, key or credentials file that is copied in, and a build argument
  with a secret name that the last stage keeps in `ENV` or uses in `RUN` (its value stays in the image history). Use `RUN --mount=type=secret`.
- `ci.unpinned_action`: an action used by a tag or branch and not by a full commit SHA. For a person, the owners in
  `[ci] trusted_actions` are exempt; for an AI agent nothing is.
- What is missed on purpose: YAML is read by a small line-and-indent reader. Flow style (`{continue-on-error: true}`) and anchors are not
  followed, and a file the reader cannot follow gives no finding. A reusable workflow in another repository is not read. A test
  command is known by its name (pytest, jest, go test, cargo test, eslint, ruff and the like), so a script of your own that runs
  the tests is not recognised.

**Size and copy-paste advice is off for people by default.** `size.*` (long functions and files, complexity, big
diffs), `perf.*` (loop findings) and `code.duplicate_block` are the "core" exception: they are not reported for a
person's change unless you name them in `[rules]` (`"size.*" = "warn"`) or use `preset = "strict"`. AI agents always get
them, and so does `aigate-lite audit --strict` (or `check --strict`). On a large existing repository these rules were
most of what `audit` reported, which is why they are off.
