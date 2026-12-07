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

Result cache (off by default): `--cache` or `[gate] cache = true` remembers which files the per-file checks
found clean, so an unchanged file is not checked again. Only clean verdicts are stored (no finding text),
signed, in two 0600 files in your user cache dir. `--no-cache` turns it off even when the config turns it
on, and also skips the registry lookup cache. It helps large changes and not small ones: compare the `C`
and `C-cache` rows (300 files) with `A` and `A-cache` (1 file) in [PERF.md](PERF.md).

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
