# Enforce it in CI (hooks can be skipped)

Hooks run on the developer's machine, so `--no-verify` (or an agent that commits that way) skips them.
The check that cannot be skipped is a required CI status on the pull request.

## GitHub Actions: the packaged action

The repository root holds a composite action (`action.yml`). It installs one exact release of aigate-lite into a virtual
environment, runs `aigate-lite ci` on the pull request, and can upload the SARIF report to code scanning. It needs no secret.

```yaml
# .github/workflows/aigate.yml
name: aigate
on:
  pull_request:
  merge_group:

permissions:
  contents: read

jobs:
  gate:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
      security-events: write          # only for upload-sarif: true; leave it out otherwise
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0              # the range needs the base branch and the merge base
          persist-credentials: false
      - uses: hitarth1812/AI-Gate@<full 40-character commit SHA of the release> # v0.9.0
        with:
          version: "0.9.0"            # the aigate-lite release to run; exact, there is no default
          # sha256: "<the wheel's SHA-256 from the release notes>"
          # upload-sarif: true
```

Pin the action by the full commit SHA of a release (a tag or a branch can be moved), like every other action in the workflow.
Dependabot's `github-actions` ecosystem can keep both pins current in pull requests you review.

| Input | Default | What it does |
|---|---|---|
| `version` | none, required | The exact aigate-lite release to install from PyPI, for example `0.9.0`. A range, a tag name or an empty value stops the job before pip runs. |
| `sha256` | empty | The SHA-256 of that release's wheel, from its release notes. When set, pip installs only a file with this hash (`--require-hashes`). |
| `strict` | `false` | `true` judges every change by the AI-agent rules (size, complexity, copy-paste and loop findings too). Only exactly `true` or `false` are accepted; anything else (`TRUE`, `yes`, an empty value) stops the job with exit 2 before Python runs. |
| `offline` | `false` | `true` skips the registry lookups for dependencies. |
| `upload-sarif` | `false` | `true` also writes a SARIF 2.1.0 report and uploads it to code scanning. Needs `security-events: write`. |
| `args` | empty | More flags for `aigate-lite ci` (for example `--summary`), separated by spaces. They are passed to it as data, never run by a shell; an option `ci` does not have (`--config`, for example) stops the job with exit 2. |

Outputs: `verdict` (`pass`, `warn`, `fix` or `block`), `risk` (0 to 100) and `findings` (the number that count).

What it does, in order: it checks `version` and `sha256`, makes a virtual environment under `$RUNNER_TEMP`, installs
`aigate-lite==<version>` (with `--no-deps`; the tool has no dependencies), and runs `aigate-lite ci --format github` so findings
appear as annotations on the pull request. The job fails when the tool exits 1 (a FIX or BLOCK) or 2 (it could not judge the
change). With `upload-sarif: true` a second run writes the SARIF file; that run only reports, the first one decides the result.

### Make it required

A check that is not required is advice. Open a pull request once so GitHub learns the check's name (the job above is called
`gate`), then Settings → Branches (or Rules → Rulesets) → protect your default branch → **Require status checks to pass** → add
`gate`. With a merge queue keep `merge_group` in `on:` so the queue runs the check too.

**Required for this to mean anything:** GitHub runs the workflow file from the pull request itself, so a pull request that
edits `.github/workflows/aigate.yml` can change what runs, for example by removing the step. The tool cannot stop that. Put the
workflow and the gate's config under CODEOWNERS and turn on **Require review from Code Owners** (or make the workflow a
ruleset-required workflow):

```
# .github/CODEOWNERS
/.github/workflows/**   @your-org/maintainers
/.aigate/**             @your-org/maintainers
```

Without that, CI is a safety net, not a boundary. The `version:` line sits in the workflow file, so a pull request could also
raise or lower it: the same CODEOWNERS rule covers it.

### Use `pull_request`, never `pull_request_target`

The workflow above runs on `pull_request`. Do not switch it to `pull_request_target` (or `workflow_run`) to get a write token
or secrets for fork pull requests. Those events run in the context of the base repository, with its secrets and a token that
can write, and a workflow that then checks out and builds the pull request's code lets a stranger's code use them. The action
needs neither: it installs a pinned release from PyPI, it only reads the pull request's files as text, and the repository's
`[[commands]]` never run in `aigate-lite ci` (the action also sets `AIGATE_NO_COMMANDS=1`). On `pull_request` the token of a
fork's pull request is read-only and has no secrets, which is all it should have.

### Permissions and fork pull requests

- The job needs `contents: read`. `security-events: write` is needed only for `upload-sarif: true`, and only then.
- A fork's pull request gets a read-only token, so the SARIF upload cannot write there. The upload step is allowed to fail
  (`continue-on-error`) and never turns the check red; the gate itself runs the same, and the annotations are still written.
  GitHub may also hold a first-time contributor's workflow until a maintainer approves it (Settings → Actions → General).
- Code scanning must be enabled for the upload to work; without it the step reports the problem and the job's result is still
  the gate's.

### Whose config is used

`aigate-lite ci` reads `.aigate/lite.toml` and `.aigate/baseline.json` **as committed at the left end of the range**: the tip of
the base branch (`origin/<base>`), the base commit named by a push or merge queue event, `CI_MERGE_REQUEST_DIFF_BASE_SHA`, or the
left side of `--range`. It is the same for a person and for an AI agent, so a pull request cannot loosen its own gate by editing
them: a rule switched off, an `[[allow]]` entry or a baseline that accepts its own findings all stay without effect, and a note
says that the change edits them. It is the tip, not the merge base, so a pull request that branched before the base tightened its
config is judged by the current config. The reverse also holds: a pull request that tightens the config is judged by the old one
and counts once it is merged. The baseline that applies is the base's entries that the pull request's tip still has (their
intersection), for a person as well as an agent: `[baseline] apply_on_push` is ignored in `ci`, and a baseline the pull request adds
accepts nothing. A first pull
request that adds `.aigate/lite.toml` is judged by the built-in defaults. `[[commands]]` never run in CI, trusted or not.

### Who is judged

There is no shell environment to look at in CI, so a pull request is judged by the person rules unless the evidence says
otherwise: **a range in which any commit has an AI trailer** (`Co-Authored-By: Claude`, `Generated-by`, `(aider)` in the author
name and the others listed in [AI_AGENTS.md](AI_AGENTS.md)) is judged by the AI-agent rules as a whole, and so is every pull
request when `strict: true`. A trailer is something a commit message says, not proof of who wrote the change: the content is
always checked, whatever the message says.

### Commits that were not checked: the trailer report

With the `commit-msg` hook installed (see [USAGE.md](USAGE.md)), a commit that passed `check --staged` carries a line such as
`Aigate-Lite: 0.9.0 pass human sha256:...`. `ci` looks at every commit of the range (merges included) and reports two things. It looks at
the newest 300 commits one by one; for any older commits it adds one `gate.bypassed` finding at the path `(range)` ("N older commits
not checked for a trailer"), a FIX when an older commit names an AI (or the run is judged as an agent's) and a WARN otherwise, and the
source line says `N not checked`:

- `gate.bypassed`: the commit has no trailer (it was made with `--no-verify`, or where the hooks are not installed).
- `gate.trailer_mismatch`: the commit has a trailer that does not fit the commit: the hash is not the commit's change under the
  configuration file of the commit's first parent (a commit's own config is also accepted when a person's commit changes
  `.aigate/lite.toml`), the line is malformed, its label is one this version does not know, or it says `human` while the commit
  names an AI (its message, or its author or committer). A line counts as a trailer only with the whole shape of one (version,
  verdict, who, hash) and never as the first line of the message, so a subject such as `aigate-lite: fix the parser` is text, not a
  trailer. A commit that was made without the hooks and then amended with them gets a trailer whose hash does not fit (re-stamp it
  with `git reset --soft HEAD^ && git commit -C HEAD@{1}`, which checks the change again).

Each is a WARN for a person's commit and a FIX for an AI-attributed commit, for every commit under `--strict` and in an agent's
environment (a `[rules]` entry of the base config changes either). The path is `(commit <12 hex digits>)`. They are never taken
into a baseline, so an old bypass cannot be accepted away. The content of the commit is checked whatever its trailer says: the
trailer only adds these two findings, and a trailer that says `agent` can only make `ci` stricter for that commit.

Exempt: a merge commit, and a squash commit with two or more well-formed trailers with different hashes (the trailers of the
squashed commits), none of which says `agent`, and whose message, author and committer name no AI, both listed in `[gate] trailer_exempt` of the base's config. A squash merge made by the server with one trailer, or none, is reported:
the trailer of a squashed commit says nothing about the pull request, which is why a required `ci` check on the pull request is
the gate and the trailer is a signal. A trailer is **a signal, not proof**: a person can type a correct-looking line for a change that
was never checked (the hash only has to match the change and the config), and it cannot show that the hook ran on this machine.
`--summary` prints `bypassed 2 (person 1, claude 1) · trailer mismatch 0 · exempt: merge 1, squash 0`, and `--format json` has
`summary.trailers`. `[gate] trailer = false` in the base's config turns the report off.

### Shallow and empty ranges fail, they never pass

`actions/checkout` fetches one commit by default. Then the base branch is not in the clone and `aigate-lite ci` exits `2` with the
fix (`fetch-depth: 0`). So does a clone that has both ends of the range but no history that joins them, and a clone whose shallow
cut hides part of the range (for example `fetch-depth: 2` on a pull request of three commits: the earlier commits cannot be
read, and a secret added and removed in them would be missed). A checkout is accepted only when nothing hidden can belong to the
range. It never reports a pass for a change it could not see.

A range that holds no commits also exits `2` (`the range is empty: is the checkout the base branch?`) when it comes from the CI
variables: the usual cause is `pull_request_target`, or a checkout of the base branch itself, where head and base are the same
commit. With an explicit `--range` an empty range exits `0` and prints a note. No `$GITHUB_OUTPUT` line is written on exit `2`.

### The command on its own

The action calls `aigate-lite ci`; you can run it yourself in any CI. It works out the range from the variables of the CI
system, in this order: `--range BASE..HEAD`, `GITHUB_BASE_REF` (a pull request), the commits named by the event file of a GitHub
push or merge queue event (`GITHUB_EVENT_PATH`), `CI_MERGE_REQUEST_DIFF_BASE_SHA` and `CI_MERGE_REQUEST_TARGET_BRANCH_NAME`
(GitLab merge requests). It prints which one it used and never guesses a branch:

```
$ aigate-lite ci
aigate-lite 0.9.0 · range origin/main..HEAD (from GITHUB_BASE_REF) · 6 files +88 −3 · agent trailer on 2 of 3 commits
```

Exit codes and the output are in [CONTRACT.md](CONTRACT.md). It accepts the formats of `check` (`--format json`, `sarif`,
`github`, `agent`), `--strict`, `--offline` and the display options, and has no option that names a config: the config is the
base's.

The result cache is off by default, and `[gate] cache = "audit"` does nothing when `CI` or `GITHUB_ACTIONS` is set. Do not
restore the tool's cache folder between jobs: a gate you rely on is run from a fresh runner, not from entries an earlier job or
a pull request could have left (`--no-cache` makes sure). The evaluation job in this repository compares every training case
with the cache off and on (`python eval/run.py --cache-compare`).

## Without the action: the copied workflow

`examples/github-actions.yml` is a workflow you copy to `.github/workflows/aigate-lite.yml` when you want the gate's script
in your repository instead of an installed release: it runs `.aigate/aigate_lite.py` (committed by `aigate-lite install --vendor`)
**from the base branch**, with the base branch's config (`--config`), `--no-commands`, annotations and a SARIF upload. The same
two requirements apply: make the `gate` job a required status, and protect `.github/workflows/**` and `.aigate/**` with CODEOWNERS.
Its first run on a branch that has no gate yet uses the pull request's own copy once, with a warning. Passing `--config` also
turns the committed baseline off for ranges, which `aigate-lite ci` does not.

## GitLab CI

`examples/gitlab-ci.yml` runs on merge-request pipelines and keeps `aigate.sarif` as an artifact. Make it blocking with
Settings → Merge requests → **Pipelines must succeed**, and run fork merge-request pipelines in the parent project (otherwise a
fork is checked against its own copy). A job that installs a pinned release can use `aigate-lite ci` instead of the copied
script (`pip install aigate-lite==<version>`, `GIT_DEPTH: 0`, then `aigate-lite ci`): GitLab's variables name the range.

## Other CI

Install a pinned release (`pip install aigate-lite==<version>`, with `--require-hashes` and the hash from the release notes if
you want) and run `aigate-lite ci --range "origin/main..HEAD"`, failing the job on a non-zero exit code. With the copied script
it is `python .aigate/aigate_lite.py check --range "origin/main..HEAD" --no-commands`, which reads the configuration of the
checked-out change unless you pass `--config` a file taken from the base. `--format json` (schema 1) and `--format sarif`
(SARIF 2.1.0) are stable outputs.
