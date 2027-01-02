# Configuration: `.aigate/lite.toml`

See `examples/lite.toml` for every key. The most useful ones:

```toml
[rules]
"suppress.type" = "warn"        # block | fix | warn | off; globs like "perf.*" work

[deps]
private = ["acme-*", "@acme/*"]                       # internal packages: skip public lookups
trusted_sources = ["https://pypi.acme.dev/simple"]
import_map = { mylib = "my-lib-dist" }                # import name -> package name

[[commands]]                    # your own checks, e.g. run tests before every push
name = "tests"
run = "python -m pytest -q"
stage = "push"                  # commit | push | both
                                # then approve them once: aigate-lite trust

[[allow]]                       # a known false positive
rule = "secrets.generic"
path = "tests/fixtures/**"      # blocking rules need a path or a fingerprint (see `check -v`)
reason = "fake credentials used by tests"
expires = 2027-06-30
```

To allow a fix- or warn-level finding for one commit: `AIGATE_ALLOW=tests.deleted git commit ...`.
Blocking findings can only be allowed through `[[allow]]`.

Result cache (off by default): `[gate] cache = "audit"` | `true` | `false`, and `[gate] cache_max_mb = 50`. `--cache` turns it on
for one `check`, `cache = true` for every `check` and `audit`, and `cache = "audit"` for `audit` and `check --all` only (not for
the commit hook or a range). `--no-cache` turns it off even when the config turns it on, and also skips the registry lookup and
symbol caches. `"audit"` is not used when `CI` or `GITHUB_ACTIONS` is set (`--cache` or `cache = true` still work there): do
not restore the cache folder between CI jobs, a fresh runner is the point of CI (see [CI.md](CI.md)). With it on, the
per-file checks of a file that was found clean are not run again while the file's git blob id is unchanged
(`PASS - risk 0/100 - <seconds>s (N files from cache)` in the text report; the output is otherwise byte for byte the same, with
and without the cache). Only the verdict "found nothing" is stored: a file with any finding, in any mode, is checked again
on every run, and nothing a check found (no message, key, name, line or number of the source) is ever written to the cache.
That makes the cache a help for large repositories that are mostly clean, and no help for a file that has findings; see
[PERF.md](PERF.md) for measured times, which is also where to look before turning it on.
An entry is used only when the file's blob ids, the tool version and source, the rule table, the configuration (except
the two cache settings), the Python version, who is checked (person or agent) and the flags `--strict`, `--deep`
and `--offline` (also `AIGATE_OFFLINE`) are all the same. Findings that depend on other files, on the network or on the change
(dependency lookups, `api.*`, duplicate blocks, test rules, scope rules) are never stored; they are recomputed every time.
Besides "found nothing" an entry holds the lexer note the check produced (`lang.fallback`, replayed under `-v`); a note that
has a quote character or could carry a secret is not stored. The provider-key patterns (a key written out, a private key
block) are never cached: they run every time. The entries are in `results-v3/` in your user cache folder, 256 files, each
entry signed with HMAC-SHA256 under a random key (`results.key`); on POSIX all are created 0600, on Windows they inherit the
folder's access list (`doctor` says that it does not check it). A bad entry is ignored alone (`-v` prints one note on stderr).
Beyond `cache_max_mb` (a number above 0, at most 100000) the oldest entries are removed; entries unused for 14 days are
dropped. A cache folder inside the repository turns the cache off for the run. A detected AI agent never reads or writes the
cache and creates no folder or key for it (see [AI_AGENTS.md](AI_AGENTS.md)). `doctor` shows whether it is on, and how to turn it
on when it is off; it creates nothing.

Parallel audit (opt in): `[gate] jobs = 1` is the default, one process, as before workers existed. `[gate] jobs = "auto"` | a whole
number, `--jobs N` (on `audit` and `check`) and the `AIGATE_JOBS` environment variable choose how many worker processes a big
audit may use; the order is `--jobs`, then `AIGATE_JOBS`, then `[gate] jobs`, then the default `1`. `"auto"` is the usable CPUs, at
most 8; a number above 8 is used as 8. An AI agent's run never starts workers, whatever these say (`-v` says "AI agent"). A bad
`--jobs` is an error, a bad `AIGATE_JOBS` is ignored with a note, and a bad `[gate] jobs` is reported as `gate.config_invalid`
(a team that still runs 0.7 sees `jobs` as an unknown key there: give those people `AIGATE_JOBS` or `--jobs` instead). Only `audit` and
`check --all` use workers, and only when at least 64 files have something left to check (files the result cache already holds
are not counted, and the provider-key pass alone does not count); with fewer, with `--jobs 1`, or when workers cannot be started
(a frozen program, no script file) everything runs in the one process, and the commit hook, `--range` and `--push` always do.
There is at most one worker for every 32 files. The output is the same bytes whatever the number of jobs (`stats.seconds` and the
text report's elapsed time aside; the text header adds `(N jobs)` only when workers ran), with the result cache off, cold and warm. A worker is a second Python process started with `-I -B` (no `PYTHON*` variable, no user site,
nothing from the script's folder, no bytecode written) that checks only the files it is sent and writes nothing; if it fails, dies
or gives up on a file, the main process checks that file itself, so nothing is lost. A worker exits at once when the main process
goes away (killed or crashed), also in the middle of a file. One job runs exactly the code of a release without workers. Python's
recursion limit counts the whole stack, so a worker is given strictly less room than the main process has where the rules run
(measured at the start, minus at least 150 frames), and a file on which any rule met a RecursionError, raised or caught, is
computed again by the main process: a file nested close to the limit gets the answer of one job whatever the number of jobs.
`-v` says on stderr whether workers ran;
`AIGATE_PROFILE=1` adds `pool_*` counters; `doctor` shows what `jobs` resolves to. For tests, `AIGATE_POOL_MIN_FILES` lowers the
64-file start (parent only) and `AIGATE_TEST_WORKER_FAULT` makes workers fail on purpose.
See [PERF.md](PERF.md) for what it gains.

Start-up (hooks): a hook installed in path or vendored mode (`install` or `install --vendor`) runs the gate through a
small loader that keeps the compiled code of the gate in
`<cache dir>/pycache` (`%LOCALAPPDATA%\aigate-lite\pycache` on Windows, `$XDG_CACHE_HOME/aigate-lite/pycache` or
`~/.cache/aigate-lite/pycache` elsewhere; `AIGATE_CACHE_DIR` moves it) and reuses it on the next run. A hook installed in installed mode
(`install --mode installed`, the default for a pip or pipx install) does not use the loader: it runs `aigate-lite` or
`python -m aigate_lite`, and Python's own bytecode cache serves it. The directory is used only when it is yours:
on POSIX owned by you with mode 0700 (a looser one is tightened, and its files are not trusted on that run); on Windows
inside your user profile (Windows permissions are not checked). It is not used, and nothing in it is read or written,
when the hook sees an AI agent (`CLAUDECODE`, `AI_AGENT`, `GEMINI_CLI` or `AIGATE_AGENT` set, or `AIGATE_PROVENANCE=agent`),
when `AIGATE_NO_BYTECODE=1` is set, or for a directory inside the repository; then the loader starts the script directly
in a second process, which costs about 100 ms more than running the script by hand on Windows.
The hook runs before any config is read, so a variable declared only in `[provenance] agent_env` is not seen: the gate
counts that run as an agent's, but the loader reuses bytecode as for a person (set `AIGATE_AGENT=1` or
`AIGATE_PROVENANCE=agent` in that agent's environment).

Committed baseline on a push (`[baseline] apply_on_push`, default `true`): a person's push or range honours the entries of
`.aigate/baseline.json` that were already committed before the change (details in
[USAGE.md](USAGE.md#existing-project-accept-todays-findings-with-baseline)). `apply_on_push = false` gives the older behaviour
back: a baseline then accepts only as many findings as the change removed. Without `--config`, for a range or a push with a base
the key is read from the base, so a change cannot switch it off for itself; for a first push to an empty remote it is read at
the tip; a push with no baseline source (a base no remote knows, an unrelated history joined to a known one, a remote sha this
clone does not know) gets no baseline and the key is not read. With `--config FILE` the value comes from that file, so the file
must not come from the change being checked, as with the rest of the CI config. A value that is not true or false counts as
true and is reported. An AI agent ignores the key.

## Commands need your approval

A cloned or pulled config can't run code on your
next commit: `[[commands]]` stay off (one `commands.untrusted` warning says so; a repo's `[rules]` can't
change that rule) until a person runs
`aigate-lite trust`, which prints every command with hidden characters escaped and records exactly that
list in `.git/aigate/trusted`. Any change to any command needs a new approval; `trust --rev <branch>`
approves a config you push but have not checked out; AI agents can't approve. `--config FILE` on the
command line counts as your own choice and is trusted (so don't point it at a file a pull request controls).
