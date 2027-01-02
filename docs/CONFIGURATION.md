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

Resource limits: `[gate] file_time_limit = 20` is the time, in seconds, the per-file rules may take for one file (a number from 0 to
86400). The limit is off by default, in the commit and push hooks too; set the key to turn it on (`0` is off), and the one value
applies to every run. When a limit is on, the rules of a timed-out stage are not reported for that file: it gets one
`gate.not_scanned` finding (a WARN for a person, a FIX for an AI agent), the other files are checked as usual, and the file's
secrets findings are kept:
all the secrets checks (provider keys, folded, split and encoded keys, generic secrets) run first for every file, outside this
limit, under a 30-second cap that `file_time_limit = 0` does not remove. An AI
agent's change is judged by the config at HEAD, so it cannot change the limit. A bad value is reported as
`gate.config_invalid` and the default is used. The 2 MB file size limit and the 4,000-character line limit are fixed (there is no
`max_file_kb` key). Setting `AIGATE_PROFILE_CHECKS=1` prints the 10 slowest (check, file) pairs of a run to stderr
(`eval/run.py --slowest` collects them over the corpus; the nightly run prints them).

Experimental rules: `[gate] experimental = false` hides the findings of every rule marked experimental from a person's change (an AI
agent still gets them); the default is `true`. An experimental rule never gives a person more than a FIX, also when `[rules]` says
`block` (a note says so). See [CONTRACT.md](CONTRACT.md#rule-maturity).

Package ecosystems: `[deps] ecosystems = ["pypi", "npm", "go"]` (the default) lists the registries the dependency rules use. Add `"crates"`
(Rust, crates.io) or `"maven"` (Java and Kotlin, Maven Central) to try those experimental checks; leave one out to switch it off. A name
that matches `[deps] private` is never looked up, so set that first: `private = ["com.acme.*", "acme-*"]`.

Trusted actions: `[ci] trusted_actions = ["actions/*", "github/*", "slsa-framework/slsa-github-generator"]` (the default) lists the
`owner/repo` patterns a person may use by a tag without a `ci.unpinned_action` finding. Setting the key replaces the list. An AI agent
is told about every action that is not pinned by a commit SHA, whatever the list says.

Check trailer: `[gate] trailer = true` (the default) makes the `commit-msg` hook add an `Aigate-Lite:` trailer to each commit that
passed `check --staged`; `trailer = false` turns it off (no trailer, and `install` leaves out the `commit-msg` hook; `aigate-lite ci`
also stops reporting commits without one). `[gate] trailer_exempt = ["merge", "squash"]` lists what `ci` does not report as
`gate.bypassed`: merge commits, and squash commits that carry two or more trailers. Remove an entry to report them too; only these
two words are accepted. Both keys are read from the config as committed at HEAD (commit time) and at the left end of the range
(`ci`), so a pull request cannot switch its own report off. The trailer's hash covers the config file, so a commit made under a
different `.aigate/lite.toml` than its first parent's is reported as `gate.trailer_mismatch` unless it is the commit that changes the file.
See [CONTRACT.md](CONTRACT.md) for the grammar.

Result cache (off by default): `[gate] cache = "audit"` | `true` | `false`, and `[gate] cache_max_mb = 50`. `--cache` turns it on
for one `check`, `cache = true` for every `check` and `audit`, and `cache = "audit"` for `audit` and `check --all` only (not for
the commit hook or a range). `--no-cache` turns it off even when the config turns it on, and also skips the registry lookup and
symbol caches. `"audit"` is not used when `CI` or `GITHUB_ACTIONS` is set (`--cache` or `cache = true` still work there): do
not restore the cache folder between CI jobs, a fresh runner is the point of CI (see [CI.md](CI.md)). With it on, the
per-file checks of a file that was found clean are not run again while the file's git blob id is unchanged
(`PASS - risk 0/100 - <seconds>s (N files from cache)` in the text report; the output is otherwise byte for byte the same, with
and without the cache). Only the verdict "found nothing" is stored: a file with any finding, in any mode, is checked again
on every run, and nothing a check found (no message, key, name, line or number of the source) is ever written to the cache.
A file served clean from the cache is not re-timed: with the cache on, a run that
comes after a clean run can list fewer files in `not_scanned` for `file_time_limit` than the same run with the cache off (a file that
timed out is never stored as clean, and an AI agent never uses the cache, so this concerns a person's run only).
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

Start-up (hooks): a hook installed in path or vendored mode (`install` or `install --vendor`) runs the gate through a
small loader that keeps the compiled code of the gate in
`<cache dir>/pycache` (`%LOCALAPPDATA%\aigate-lite\pycache` on Windows, `$XDG_CACHE_HOME/aigate-lite/pycache` or
`~/.cache/aigate-lite/pycache` elsewhere; `AIGATE_CACHE_DIR` moves it) and reuses it on the next run. A hook installed in installed mode
(`install --mode installed`, the default for a pip or pipx install) does not use the loader: it runs `aigate-lite` or
`python -m aigate_lite`, and Python's own bytecode cache serves it. The directory is used only when it is yours:
on POSIX owned by you with mode 0700 (a looser one is tightened, and its files are not trusted on that run); on Windows
inside your user profile (Windows permissions are not checked). It is not used, and nothing in it is read or written,
when the hook sees an AI agent (`CLAUDECODE`, `AI_AGENT`, `GEMINI_CLI`, `AIGATE_AGENT`, `CODEX_THREAD_ID`, `CURSOR_AGENT`,
`OPENCODE` or `CLINE_ACTIVE` set, or `AIGATE_PROVENANCE=agent`),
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

## `[agents]`: the block `agents-md` writes

```toml
[agents]
file = "AGENTS.md"                                     # where `aigate-lite agents-md --write` puts the block (default)
extra = ["Run the whole suite with `make test` before you stop."]   # your own fixed lines, added to the block
```

`file` is a plain relative path inside the repository (at most 200 characters; no `..`, no absolute or drive path, no backslash, no
part named `.git` or `.aigate` at any depth, no part that ends in a dot or a space or is a Windows device name or a short name like
`GIT~1`) and names a text file for agent instructions: `*.md`, `*.mdc`, `*.txt`, `.cursorrules`, `.windsurfrules` or `.clinerules`, so a
setting can never aim `--write` at a workflow, hook, manifest or other file that runs or configures code; `--write` also resolves the real
path and refuses a symbolic link or junction on the way. `extra` is a list of at most 20
single-line texts of at most 200 characters of visible text: no control, format, zero-width, bidirectional, tag, variation-selector,
filler, combining-joiner, Khmer or Mongolian invisible, private-use or unassigned character and no space other than the plain one. An invalid `file` falls back to `AGENTS.md`, and an invalid
`extra` line is left out; each is reported as a `gate.config_invalid` finding. These keys only change the text `agents-md` prints and
where `--write` writes it; they cannot loosen a check. An AI agent's run reads this section from HEAD like the rest of the config.

## Paths an AI agent may not change

`[paths] forbidden_for_agents` lists them (a change to one is a `scope.forbidden_path` BLOCK for an AI agent). The default is
`.aigate/**`, `.github/workflows/**`, `.pre-commit-config.yaml`, `.husky/**`, `lefthook.yml`, `go.work`, `go.work.sum`,
`.claude/settings.json` and `.claude/settings.local.json`; setting the key replaces the whole list. The two Claude settings files
hold the agent hook ([AI_AGENTS.md](AI_AGENTS.md)); for a person, a change to them is the `gate.config_changed` warning. The
agent hook refuses its own writes to `.git/**`, `.aigate/**` and those two files as well, whatever this list says.

## Commands need your approval

A cloned or pulled config can't run code on your
next commit: `[[commands]]` stay off (one `commands.untrusted` warning says so; a repo's `[rules]` can't
change that rule) until a person runs
`aigate-lite trust`, which prints every command with hidden characters escaped and records exactly that
list in `.git/aigate/trusted`. Any change to any command needs a new approval; `trust --rev <branch>`
approves a config you push but have not checked out; AI agents can't approve. `--config FILE` on the
command line counts as your own choice and is trusted (so don't point it at a file a pull request controls).

`AIGATE_NO_COMMANDS=1` makes `check` skip every `[[commands]]` entry, trusted or not, and say so in one note (only when the
config has any). `aigate-lite ci` never runs them, with or without the variable. Set it wherever a pull request's
configuration must not run code (see [CI.md](CI.md)).
