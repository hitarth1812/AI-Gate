"""`aigate-lite ci`: the range from the CI variables (GitHub, GitLab, or --range) with the source printed, the base of the range
as the only config and baseline for everyone, [[commands]] that never run, a shallow clone that exits 2 with its fix, the
agent rules for a range that holds an AI trailer or for --strict, and the $GITHUB_OUTPUT file."""
import json
import subprocess
import sys

import pytest

from conftest import SCRIPT, GitRepo, aigate, find, rules
from test_ci import assert_minimal_sarif
from trailer_helpers import ref_change_id, ref_trailer_hash

EVAL = "def f(y):\n    return " + "ev" + "al(y)\n"            # built at run time: this file is scanned by the repository's own gate
TRAILER = "Co-Authored-By: Claude <noreply@anthropic.com>"
NEUTRAL = ("CI", "GITHUB_ACTIONS", "GITHUB_BASE_REF", "GITHUB_HEAD_REF", "GITHUB_EVENT_NAME", "GITHUB_EVENT_PATH", "GITHUB_OUTPUT",
           "GITLAB_CI", "CI_PIPELINE_SOURCE", "CI_MERGE_REQUEST_TARGET_BRANCH_NAME", "CI_MERGE_REQUEST_DIFF_BASE_SHA",
           "CI_MERGE_REQUEST_TARGET_BRANCH_SHA", "AIGATE_NO_COMMANDS", "AIGATE_PROVENANCE")


def env(**extra):
    """Every variable `ci` reads set empty, then `extra`: repo.run() merges over the runner's own environment, which on a CI
    runner holds GITHUB_BASE_REF and friends."""
    return {**{k: "" for k in NEUTRAL}, **extra}


def long_function(n=70):
    return "def long_fn(x):\n" + "".join(f"    x = x + {i}\n" for i in range(n)) + "    return x\n"


NO_TRAILER = "version = 1\n[gate]\ntrailer = false\n"


def pull_request(repo, commits, base=None, trailer=True):
    """main holds `base` (and README.md); refs/remotes/origin/main points at it, as a full checkout leaves it; the branch `topic`
    holds one commit per (message, files) in `commits`. These commits are made with --no-verify, so `ci` reports each as a commit
    without a trailer; a test about something else passes `trailer=False`, which puts `[gate] trailer = false` into the base."""
    if not trailer:
        base = {**(base or {}), ".aigate/lite.toml": NO_TRAILER}
    for rel, text in (base or {}).items():
        repo.write(rel, text)
    if base:
        repo.commit("base")
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    repo.git("checkout", "-q", "-b", "topic")
    for message, files in commits:
        for rel, text in files.items():
            repo.write(rel, text)
        repo.commit(message)


def ci(repo, *args, **extra):
    return repo.run("ci", "--offline", *args, env=env(**extra))


def ci_json(repo, *args, **extra):
    proc = ci(repo, "--format", "json", *args, **extra)
    assert proc.returncode in (0, 1), proc.stderr + proc.stdout
    data = json.loads(proc.stdout)
    data["code"], data["stderr"] = proc.returncode, proc.stderr
    return data


def github(repo, *args, **extra):
    return ci_json(repo, *args, GITHUB_BASE_REF="main", **extra)


def clone_of(origin, path, *args, repo):
    """A clone of the fixture repository in `path` (`args` are `git clone` options), run through the same test environment."""
    subprocess.run(["git", "clone", "-q", *args, origin.path.resolve().as_uri(), str(path)], check=True, capture_output=True,
                   env=origin.env)
    other = GitRepo.__new__(GitRepo)
    other.path, other.env = path, repo.env
    return other


# ---- the range and its source -------------------------------------------------------------------------------------

def test_the_range_comes_from_the_github_variables_and_the_source_is_printed_first(repo):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    proc = ci(repo, "--color", "never", GITHUB_BASE_REF="main")
    first = proc.stdout.splitlines()[0]
    assert proc.returncode == 1, proc.stderr + proc.stdout
    assert first.startswith(f"aigate-lite {aigate.__version__} · range origin/main..HEAD (from GITHUB_BASE_REF)"), first
    assert "1 file +2 " in first and "no agent trailer in 1 commit" in first, first


def test_the_range_comes_from_the_gitlab_variables(repo):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    named = ci_json(repo, CI_MERGE_REQUEST_TARGET_BRANCH_NAME="main")
    assert "range origin/main..HEAD (from CI_MERGE_REQUEST_TARGET_BRANCH_NAME)" in named["stderr"]
    assert named["label"] == "range origin/main..HEAD" and "security.eval" in rules(named, action=None)
    sha = repo.git("rev-parse", "main").stdout.strip()                 # the diff base GitLab names wins over the branch name
    by_sha = ci_json(repo, CI_MERGE_REQUEST_DIFF_BASE_SHA=sha, CI_MERGE_REQUEST_TARGET_BRANCH_NAME="nothing")
    assert f"range {sha}..HEAD (from CI_MERGE_REQUEST_DIFF_BASE_SHA)" in by_sha["stderr"]
    assert "security.eval" in rules(by_sha, action=None)


def test_an_explicit_range_wins_over_the_variables(repo):
    pull_request(repo, [("add f", {"app.py": EVAL}), ("more", {"b.py": "x = 1\n"})], trailer=False)
    data = ci_json(repo, "--range", "HEAD~1..HEAD", GITHUB_BASE_REF="main")
    assert "range HEAD~1..HEAD (from --range)" in data["stderr"] and data["label"] == "range HEAD~1..HEAD"
    assert data["code"] == 0 and not rules(data, action=None)


def test_a_push_event_names_its_range_in_the_event_file(repo, tmp_path):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"before": repo.git("rev-parse", "main").stdout.strip(),
                                 "after": repo.git("rev-parse", "HEAD").stdout.strip()}), encoding="utf-8")
    data = ci_json(repo, GITHUB_EVENT_NAME="push", GITHUB_EVENT_PATH=str(event))
    assert "(from GITHUB_EVENT_PATH)" in data["stderr"] and "security.eval" in rules(data, action=None)


def test_a_merge_group_event_names_its_range_in_the_event_file(repo, tmp_path):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"merge_group": {"base_sha": repo.git("rev-parse", "main").stdout.strip(),
                                                 "head_sha": repo.git("rev-parse", "HEAD").stdout.strip()}}), encoding="utf-8")
    data = ci_json(repo, GITHUB_EVENT_NAME="merge_group", GITHUB_EVENT_PATH=str(event))
    assert "(from GITHUB_EVENT_PATH)" in data["stderr"] and "security.eval" in rules(data, action=None)


def test_a_push_to_a_new_branch_or_a_garbage_event_file_exits_2_and_never_guesses(repo, tmp_path):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    for body in ({"before": "0" * 40, "after": repo.git("rev-parse", "HEAD").stdout.strip()}, ["not", "a", "mapping"], "{"):
        event = tmp_path / "event.json"
        event.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
        proc = ci(repo, GITHUB_EVENT_NAME="push", GITHUB_EVENT_PATH=str(event))
        assert proc.returncode == 2 and "--range" in proc.stderr and proc.stdout == "", (body, proc.stderr)


def test_without_a_source_ci_exits_2_and_never_guesses_a_branch(repo):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    proc = ci(repo)
    assert proc.returncode == 2 and proc.stdout == ""
    assert "cannot tell the range" in proc.stderr and "aigate-lite ci --range" in proc.stderr


def test_an_explicit_empty_range_passes_with_a_note(repo):
    pull_request(repo, [])
    proc = ci(repo, "--color", "never", "--range", "origin/main..HEAD")
    assert proc.returncode == 0, proc.stderr
    assert "0 files" in proc.stdout.splitlines()[0] and "0 commits" in proc.stdout.splitlines()[0]
    assert "the range is empty" in proc.stderr


def test_an_empty_range_from_a_ci_variable_exits_2_and_writes_no_output(repo, tmp_path):
    pull_request(repo, [])                                     # HEAD is the base branch: a checkout of the wrong commit
    out = tmp_path / "out.txt"
    proc = ci(repo, GITHUB_BASE_REF="main", GITHUB_OUTPUT=str(out))
    assert proc.returncode == 2 and proc.stdout == "" and not out.exists(), proc.stdout
    assert "the range is empty" in proc.stderr and "is the checkout the base branch?" in proc.stderr
    sha = repo.git("rev-parse", "HEAD").stdout.strip()
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"before": sha, "after": sha}), encoding="utf-8")
    proc = ci(repo, GITHUB_EVENT_NAME="push", GITHUB_EVENT_PATH=str(event), GITHUB_OUTPUT=str(out))
    assert proc.returncode == 2 and "the range is empty" in proc.stderr and not out.exists()
    proc = ci(repo, CI_MERGE_REQUEST_TARGET_BRANCH_NAME="main")
    assert proc.returncode == 2 and "the range is empty" in proc.stderr


def test_an_unreadable_or_deeply_nested_event_file_exits_2_with_a_clean_message(repo, tmp_path):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    event = tmp_path / "event.json"
    for text in ("[" * 200000, '{"before": ' * 5000, ""):
        event.write_text(text, encoding="utf-8")
        for name in ("push", "merge_group"):
            proc = ci(repo, GITHUB_EVENT_NAME=name, GITHUB_EVENT_PATH=str(event))
            assert proc.returncode == 2 and proc.stdout == "", (name, proc.stderr[-200:])
            assert "cannot read the event file" in proc.stderr and "internal error" not in proc.stderr, proc.stderr[-200:]
    proc = ci(repo, GITHUB_EVENT_NAME="push", GITHUB_EVENT_PATH=str(tmp_path / "missing.json"))
    assert proc.returncode == 2 and "cannot read the event file" in proc.stderr


def test_the_machine_formats_keep_stdout_clean_and_the_source_line_goes_to_stderr(repo):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    data = github(repo)
    assert data["tool"] == "aigate-lite" and data["stderr"].startswith(f"aigate-lite {aigate.__version__} · range origin/main..HEAD")
    proc = ci(repo, "--format", "sarif", GITHUB_BASE_REF="main")
    assert proc.returncode == 1 and proc.stderr.startswith("aigate-lite ")
    assert_minimal_sarif(json.loads(proc.stdout))
    proc = ci(repo, "--format", "github", GITHUB_BASE_REF="main")
    assert proc.returncode == 1 and "::error " in proc.stdout and "aigate-lite verdict:" in proc.stdout


def test_exit_codes_pass_0_and_fix_or_block_1(repo):
    pull_request(repo, [("add a clean file", {"app.py": "x = 1\n"})])
    assert github(repo)["code"] == 0
    repo.write("bad.py", EVAL)
    repo.commit("add bad")
    assert github(repo)["code"] == 1


# ---- a missing base or a cut history ------------------------------------------------------------------------------

def test_a_missing_base_exits_2_with_the_full_history_fix(repo):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    repo.git("update-ref", "-d", "refs/remotes/origin/main")
    proc = ci(repo, GITHUB_BASE_REF="main")
    assert proc.returncode == 2 and proc.stdout == "", proc.stdout
    assert "origin/main" in proc.stderr and "fetch-depth: 0" in proc.stderr and "GIT_DEPTH: 0" in proc.stderr, proc.stderr
    proc = ci(repo, CI_MERGE_REQUEST_TARGET_BRANCH_NAME="main")
    assert proc.returncode == 2 and "fetch-depth: 0" in proc.stderr
    proc = ci(repo, "--range", "origin/main..HEAD")
    assert proc.returncode == 2 and "origin/main" in proc.stderr


def test_a_missing_event_commit_exits_2_with_the_fix(repo, tmp_path):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"before": "a" * 40, "after": repo.git("rev-parse", "HEAD").stdout.strip()}), encoding="utf-8")
    proc = ci(repo, GITHUB_EVENT_NAME="push", GITHUB_EVENT_PATH=str(event))
    assert proc.returncode == 2 and "fetch-depth: 0" in proc.stderr and proc.stdout == ""


def merge_commit_origin(repo):
    """origin: main (m1, m2) and the pull request branch (f1 on m1); `pr-merge` is the merge of both, like refs/pull/N/merge."""
    repo.write("m.txt", "1\n")
    repo.commit("m1")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("app.py", EVAL)
    repo.commit("f1")
    repo.git("checkout", "-q", "main")
    repo.write("m.txt", "2\n")
    repo.commit("m2")
    repo.git("checkout", "-q", "-b", "pr-merge")
    repo.git("merge", "-q", "--no-ff", "-m", "merge", "feature")
    repo.git("checkout", "-q", "main")


def test_a_depth_1_checkout_exits_2_with_the_fix(repo, tmp_path):
    merge_commit_origin(repo)
    clone = clone_of(repo, tmp_path / "c1", "--depth", "1", "--branch", "pr-merge", repo=repo)
    proc = clone.run("ci", "--offline", env=env(GITHUB_BASE_REF="main"))
    assert proc.returncode == 2 and proc.stdout == "", proc.stdout
    assert "fetch-depth: 0" in proc.stderr and "shallow" in proc.stderr, proc.stderr


def test_a_depth_2_checkout_that_hides_part_of_the_pull_request_exits_2(repo, tmp_path):
    merge_commit_origin(repo)                                  # main moved on after the pull request branched: its parent is hidden
    clone = clone_of(repo, tmp_path / "c2", "--depth", "2", "--branch", "pr-merge", repo=repo)
    clone.git("fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
    proc = clone.run("ci", "--offline", "--format", "json", env=env(GITHUB_BASE_REF="main"))
    assert proc.returncode == 2 and proc.stdout == "", proc.stdout
    assert "fetch-depth: 0" in proc.stderr and "shallow" in proc.stderr, proc.stderr


def tip_merge_origin(repo):
    """origin: main (m1) and a pull request of one commit on it (f1); `pr-merge` merges them, like refs/pull/N/merge."""
    repo.write("m.txt", "1\n")
    repo.commit("m1")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("app.py", EVAL)
    repo.add()
    good = ref_trailer_hash("none", ref_change_id(repo, repo.git("rev-parse", "HEAD").stdout.strip()))      # f1 as the hooks stamp it
    repo.commit(f"f1\n\nAigate-Lite: {aigate.__version__} pass human sha256:{good}")
    repo.git("checkout", "-q", "main")
    repo.git("checkout", "-q", "-b", "pr-merge")
    repo.git("merge", "-q", "--no-ff", "-m", "merge", "feature")
    repo.git("checkout", "-q", "main")


def test_a_depth_2_checkout_of_a_pull_request_on_the_base_tip_with_the_base_fetched_is_judged(repo, tmp_path):
    tip_merge_origin(repo)
    clone = clone_of(repo, tmp_path / "c2", "--depth", "2", "--branch", "pr-merge", repo=repo)
    clone.git("fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
    proc = clone.run("ci", "--offline", "--format", "json", env=env(GITHUB_BASE_REF="main"))
    assert proc.returncode == 1, proc.stderr + proc.stdout
    data = json.loads(proc.stdout)
    hits = find(data, "security.eval")
    assert [h["path"] for h in hits] == ["app.py"] and data["stats"]["files"] == 1 and data["stats"]["added"] == 2, data["stats"]
    assert not [f for f in data["findings"] if f["rule"].startswith("gate.")]      # the cut commit is not read as a whole tree


def test_a_base_whose_history_is_cut_off_from_the_head_exits_2(repo, tmp_path):
    merge_commit_origin(repo)
    clone = clone_of(repo, tmp_path / "c3", "--depth", "1", "--branch", "feature", repo=repo)
    clone.git("fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
    proc = clone.run("ci", "--offline", env=env(GITHUB_BASE_REF="main"))
    assert proc.returncode == 2 and proc.stdout == "", proc.stdout
    assert "fetch-depth: 0" in proc.stderr and "origin/main" in proc.stderr, proc.stderr


KEY = "AKIA" + "q7xk2mzp4wlr9tvb".upper()               # built at run time: this file is scanned by the repository's own gate


def secret_pull_request(repo):
    """main (a.py); a pull request of three commits: c1 adds a key, c2 removes it, c3 adds b.py; pull/1 is its merge commit."""
    repo.write("a.py", "def f():\n    return 1\n")
    repo.commit("base")
    repo.git("checkout", "-q", "-b", "pr")
    repo.write("a.py", f'AWS = "{KEY}"\ndef f():\n    return 1\n')
    repo.commit("c1 add a secret")
    repo.write("a.py", "def f():\n    return 1\n")
    repo.commit("c2 remove it")
    repo.write("b.py", "x = 1\n")
    repo.commit("c3")
    repo.git("checkout", "-q", "-b", "mergeref", "main")
    repo.git("merge", "-q", "--no-ff", "-m", "merge pr", "pr")
    repo.git("update-ref", "refs/pull/1/merge", "mergeref")
    repo.git("checkout", "-q", "main")


def checkout_pull(repo, path, depth):
    """What actions/checkout does for a pull request, then the base fetched by itself at depth 1."""
    path.mkdir()
    other = GitRepo.__new__(GitRepo)
    other.path, other.env = path, repo.env
    other.git("init", "-q")
    other.git("remote", "add", "origin", repo.path.resolve().as_uri())
    other.git("fetch", "-q", "--no-tags", f"--depth={depth}", "origin", "refs/pull/1/merge")
    other.git("checkout", "-q", "FETCH_HEAD")
    other.git("fetch", "-q", "--no-tags", "--depth=1", "origin", "main:refs/remotes/origin/main")
    return other


@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_shallow_checkout_that_hides_part_of_the_range_exits_2_and_never_passes(repo, tmp_path, depth):
    secret_pull_request(repo)
    clone = checkout_pull(repo, tmp_path / f"d{depth}", depth)
    proc = clone.run("ci", "--offline", "--no-cache", env=env(GITHUB_BASE_REF="main"))
    assert proc.returncode == 2 and "PASS" not in proc.stdout.upper(), proc.stdout + proc.stderr
    assert "fetch-depth: 0" in proc.stderr and "shallow" in proc.stderr, proc.stderr


def test_a_checkout_deep_enough_to_hold_the_whole_range_finds_the_removed_secret(repo, tmp_path):
    secret_pull_request(repo)
    clone = checkout_pull(repo, tmp_path / "d4", 4)
    proc = clone.run("ci", "--offline", "--no-cache", "--format", "json", env=env(GITHUB_BASE_REF="main"))
    assert proc.returncode == 1, proc.stderr + proc.stdout
    hits = find(json.loads(proc.stdout), "secrets.hardcoded")
    assert hits and all(h["action"] == "block" for h in hits)


def three_commit_secret_pull_request(repo):
    """c1 adds a key, c2 removes it, c3 adds b.py, on top of origin/main (which holds a.py)."""
    pull_request(repo, [("c1 add a secret", {"a.py": f'AWS = "{KEY}"\n'}), ("c2 remove it", {"a.py": "x = 1\n"}),
                        ("c3", {"b.py": "y = 1\n"})], base={"a.py": "x = 1\n"})
    return repo.git("rev-parse", "HEAD~1").stdout.strip()


@pytest.mark.parametrize("who", ["person", "agent"])
@pytest.mark.parametrize("variable", ["GITHUB_BASE_REF", "CI_MERGE_REQUEST_TARGET_BRANCH_NAME"])
@pytest.mark.parametrize("kind", ["tag", "branch"])
def test_a_tag_or_a_branch_named_like_the_remote_ref_cannot_move_the_left_end_of_the_range(repo, kind, variable, who):
    extra = {"CLAUDECODE": "1"} if who == "agent" else {}
    middle = three_commit_secret_pull_request(repo)
    control = ci_json(repo, **{variable: "main"}, **extra)
    assert control["code"] == 1 and find(control, "secrets.hardcoded"), control["findings"]
    repo.git(kind, "origin/main", middle)                      # git reads a bare `origin/main` as this tag or branch first
    data = ci_json(repo, **{variable: "main"}, **extra)
    assert data["code"] == 1 and [f["action"] for f in find(data, "secrets.hardcoded")] == ["block"], data["findings"]
    assert data["label"] == "range origin/main..HEAD" and {k: data["stats"][k] for k in ("files", "added", "removed")} == {k: control["stats"][k] for k in ("files", "added", "removed")}
    assert "range origin/main..HEAD (from " in data["stderr"]


def test_the_left_end_from_an_event_or_a_sha_variable_is_resolved_as_a_commit(repo, tmp_path):
    three_commit_secret_pull_request(repo)
    base = repo.git("rev-parse", "main").stdout.strip()
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"before": base, "after": repo.git("rev-parse", "HEAD").stdout.strip()}), encoding="utf-8")
    pushed = ci_json(repo, GITHUB_EVENT_NAME="push", GITHUB_EVENT_PATH=str(event))
    by_sha = ci_json(repo, CI_MERGE_REQUEST_DIFF_BASE_SHA=base)
    for data in (pushed, by_sha):
        assert data["code"] == 1 and find(data, "secrets.hardcoded"), data["findings"]
    assert by_sha["label"] == f"range {base}..HEAD" and f"range {base}..{repo.git('rev-parse', 'HEAD').stdout.strip()}" in pushed["label"]


# ---- the config and the baseline come from the base, for everyone -------------------------------------------------

LOOSEN = 'version = 1\n[rules]\n"security.eval" = "off"\n'
ALLOW = 'version = 1\n[[allow]]\nrule = "security.eval"\nreason = "added by the pull request"\n'


@pytest.mark.parametrize("who", ["person", "agent"])
@pytest.mark.parametrize("config", [LOOSEN, ALLOW], ids=["rule-off", "allow-entry"])
def test_a_pull_request_cannot_loosen_its_own_gate_through_the_config(repo, config, who):
    extra = {"CLAUDECODE": "1"} if who == "agent" else {}
    pull_request(repo, [("add f and loosen the gate", {"app.py": EVAL, ".aigate/lite.toml": config})])
    data = github(repo, **extra)
    assert "security.eval" in rules(data, action=None) and data["code"] == 1, data["findings"]
    assert data["config"] == "built-in defaults"                       # the base has none: the defaults, not the pull request's file


def test_the_base_config_applies_even_when_the_pull_request_deletes_it(repo):
    base = {".aigate/lite.toml": 'version = 1\n[rules]\n"security.eval" = "block"\n'}
    pull_request(repo, [("remove the config", {"app.py": EVAL})], base=base)
    repo.git("rm", "-q", ".aigate/lite.toml")
    repo.commit("delete the config")
    data = github(repo)
    assert [f["action"] for f in find(data, "security.eval")] == ["block"] and "@" in data["config"]


@pytest.mark.parametrize("who", ["person", "agent"])
def test_a_baseline_added_by_the_pull_request_accepts_nothing(repo, who):
    extra = {"CLAUDECODE": "1"} if who == "agent" else {}
    pull_request(repo, [("add f", {"app.py": EVAL})])
    proc = repo.run("baseline", env=env(AIGATE_PROVENANCE="human"))
    assert proc.returncode == 0, proc.stderr + proc.stdout
    repo.commit("accept everything")
    data = github(repo, **extra)
    assert "security.eval" in rules(data, action=None) and data["code"] == 1, data["findings"]


def test_the_baseline_of_the_base_still_accepts_what_the_base_already_had(repo):
    repo.write("old.py", EVAL)
    repo.commit("old code with a finding")
    assert repo.run("baseline", env=env(AIGATE_PROVENANCE="human")).returncode == 0
    repo.commit("adopt a baseline")
    pull_request(repo, [("edit the old line and add a new one", {"old.py": EVAL.replace("(y)\n", "(y)  # kept\n"), "new.py": EVAL})])
    data = github(repo)
    assert [f["path"] for f in find(data, "security.eval") if not f["allowed"]] == ["new.py"], data["findings"]


@pytest.mark.parametrize("who", ["person", "agent"])
def test_the_config_comes_from_the_left_end_of_the_range_not_from_the_merge_base(repo, who):
    extra = {"CLAUDECODE": "1"} if who == "agent" else {}
    repo.write("m.txt", "1\n")
    repo.commit("m1")
    repo.git("checkout", "-q", "-b", "topic")
    repo.write("app.py", EVAL)
    repo.commit("the pull request, branched before the base tightened its config")
    repo.git("checkout", "-q", "main")
    repo.write(".aigate/lite.toml", 'version = 1\n[rules]\n"security.eval" = "block"\n')
    repo.commit("the base tightens a rule")
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    repo.git("checkout", "-q", "--detach", "topic")            # the head commit, not a merge with the base
    data = github(repo, **extra)
    assert [f["action"] for f in find(data, "security.eval")] == ["block"], data["findings"]
    assert "@" in data["config"] and data["code"] == 1


# ---- [[commands]] never run -------------------------------------------------------------------------------------------

def touch_config(extra=""):
    return ('version = 1\n[[commands]]\nname = "touch"\nstage = "both"\nrun = \'"' + sys_python() + '" touch_pwned.py\'\n' + extra)


def sys_python():
    return sys.executable.replace("\\", "/")


PWNED = 'open("pwned", "w").close()\n'


def test_commands_of_the_base_and_of_the_pull_request_never_run_in_ci(repo):
    pull_request(repo, [("add a command and a change", {"app.py": "x = 1\n", ".aigate/lite.toml": touch_config()})],
                 base={"touch_pwned.py": PWNED, ".aigate/lite.toml": touch_config()})
    assert repo.run("trust", env=env(AIGATE_PROVENANCE="human")).returncode == 0       # trusted, so `check` would run it
    control = repo.run("check", "--range", "origin/main..HEAD", "--offline", env=env(AIGATE_PROVENANCE="human"))
    assert control.returncode == 0 and (repo.path / "pwned").exists(), control.stdout + control.stderr   # the control runs it
    (repo.path / "pwned").unlink()
    data = github(repo)
    assert not (repo.path / "pwned").exists() and not find(data, "commands.failed") and not find(data, "commands.untrusted")
    assert len([n for n in data["notes"] if "[[commands]]" in n]) == 1, data["notes"]
    agent = github(repo, CLAUDECODE="1")
    assert not (repo.path / "pwned").exists() and len([n for n in agent["notes"] if "[[commands]]" in n]) == 1


def test_a_config_flag_cannot_bring_commands_into_ci(repo):
    pull_request(repo, [("add f", {"app.py": "x = 1\n", "touch_pwned.py": PWNED, "own.toml": touch_config()})])
    for flags in (["--config", "own.toml"], ["--config=own.toml"], ["--no-commands", "--config", "own.toml"]):
        proc = ci(repo, *flags, GITHUB_BASE_REF="main")
        assert proc.returncode == 2 and "unrecognized arguments" in proc.stderr and proc.stdout == "", (flags, proc.stderr)
        assert not (repo.path / "pwned").exists()


def test_no_commands_variable_skips_the_commands_of_check_with_one_note(repo):
    repo.write("touch_pwned.py", PWNED)
    repo.write("own.toml", touch_config())
    repo.write("a.py", "x = 1\n")
    repo.add()
    control = repo.run("check", "--staged", "--config", "own.toml", "--format", "json", env=env())
    assert control.returncode == 0 and (repo.path / "pwned").exists(), control.stderr       # --config counts as trusted: it runs
    (repo.path / "pwned").unlink()
    proc = repo.run("check", "--staged", "--config", "own.toml", "--format", "json", env=env(AIGATE_NO_COMMANDS="1"))
    assert proc.returncode == 0 and not (repo.path / "pwned").exists(), proc.stderr
    notes = [n for n in json.loads(proc.stdout)["notes"] if "AIGATE_NO_COMMANDS" in n]
    assert len(notes) == 1 and "[[commands]]" in notes[0], notes


def test_no_commands_variable_says_nothing_when_there_is_nothing_to_skip(repo):
    repo.write("a.py", "x = 1\n")
    repo.add()
    proc = repo.run("check", "--staged", "--format", "json", env=env(AIGATE_NO_COMMANDS="1"))
    assert not [n for n in json.loads(proc.stdout)["notes"] if "AIGATE_NO_COMMANDS" in n]


def test_no_commands_variable_is_read_as_1_only(repo):
    repo.write("touch_pwned.py", PWNED)
    repo.write("own.toml", touch_config())
    repo.write("a.py", "x = 1\n")
    repo.add()
    for value in ("", "0", "no"):
        repo.run("check", "--staged", "--config", "own.toml", env=env(AIGATE_NO_COMMANDS=value))
        assert (repo.path / "pwned").exists(), value
        (repo.path / "pwned").unlink()


# ---- who is judged by which rules ---------------------------------------------------------------------------------

def test_a_range_without_a_trailer_is_judged_by_the_person_rules_and_names_it(repo):
    pull_request(repo, [("add a long function", {"long.py": long_function()})])
    data = github(repo)
    assert data["provenance"]["kind"] == "human" and "size.function_length" not in rules(data, action=None)
    assert "no agent trailer in 1 commit" in ci(repo, GITHUB_BASE_REF="main").stdout.splitlines()[0]


@pytest.mark.parametrize("who", ["person", "agent"])
def test_one_ai_trailer_among_three_commits_makes_the_whole_range_agent(repo, who):
    extra = {"CLAUDECODE": "1"} if who == "agent" else {}
    pull_request(repo, [("first", {"a.py": "x = 1\n"}), (f"second\n\n{TRAILER}", {"long.py": long_function()}),
                        ("third", {"c.py": "y = 2\n"})])
    data = github(repo, **extra)
    assert data["provenance"]["kind"] == "agent" and "size.function_length" in rules(data, action=None), data["provenance"]
    line = ci(repo, "--color", "never", GITHUB_BASE_REF="main", **extra).stdout.splitlines()[0]
    assert "agent trailer on 1 of 3 commits" in line.split(" \u00b7 "), line      # the aigate trailer count follows it


def test_strict_judges_a_person_range_by_the_agent_rules(repo):
    pull_request(repo, [("add a long function", {"long.py": long_function()})])
    plain = github(repo)
    strict = github(repo, "--strict")
    assert "size.function_length" not in rules(plain, action=None)
    assert strict["provenance"]["kind"] == "agent" and "size.function_length" in rules(strict, action=None)


def test_an_agent_is_never_judged_softer_than_a_person_in_ci(repo):
    pull_request(repo, [("add a long function and an eval", {"long.py": long_function(), "app.py": EVAL}),
                        ("loosen", {".aigate/lite.toml": LOOSEN})])
    order = {"pass": 0, "warn": 1, "fix": 2, "block": 3}
    person, agent = github(repo), github(repo, CLAUDECODE="1")
    by_path = {}
    for f in agent["findings"]:
        if not f["allowed"]:
            by_path[f["path"]] = max(by_path.get(f["path"], 0), order[f["action"]])
    for f in person["findings"]:
        if not f["allowed"]:                                           # the same file is judged at least as hard (a rule may differ)
            assert by_path.get(f["path"], -1) >= order[f["action"]], (f["rule"], f["path"], f["action"], by_path)
    assert order[agent["verdict"]] >= order[person["verdict"]] and agent["risk"] >= person["risk"]


# ---- $GITHUB_OUTPUT -------------------------------------------------------------------------------------------------

def read_output(path):
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines())


def test_the_outputs_are_appended_to_the_github_output_file(repo, tmp_path):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    out = tmp_path / "out.txt"
    out.write_text("earlier=kept\n", encoding="utf-8")
    data = ci_json(repo, GITHUB_BASE_REF="main", GITHUB_OUTPUT=str(out))
    got = read_output(out)
    active = [f for f in data["findings"] if not f["allowed"]]
    assert got["earlier"] == "kept" and got["verdict"] == data["verdict"] and data["verdict"] in ("fix", "block")
    assert got["risk"] == f"{data['risk']:g}" and got["findings"] == str(len(active)) and int(got["findings"]) >= 1
    assert out.read_text(encoding="utf-8").count("verdict=") == 1


def test_the_outputs_of_a_clean_range_and_no_file_without_the_variable(repo, tmp_path):
    pull_request(repo, [("add a clean file", {"app.py": "x = 1\n"})], trailer=False)
    out = tmp_path / "out.txt"
    ci_json(repo, GITHUB_BASE_REF="main", GITHUB_OUTPUT=str(out))
    assert read_output(out) == {"verdict": "pass", "risk": "0", "findings": "0"}
    ci_json(repo, GITHUB_BASE_REF="main")
    assert not [p for p in tmp_path.iterdir() if p.name not in ("out.txt", "repo", "cache")]


def test_a_run_that_fails_writes_no_outputs_and_an_unwritable_output_file_does_not_change_the_exit_code(repo, tmp_path):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    repo.git("update-ref", "-d", "refs/remotes/origin/main")
    out = tmp_path / "out.txt"
    assert ci(repo, GITHUB_BASE_REF="main", GITHUB_OUTPUT=str(out)).returncode == 2 and not out.exists()
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    proc = ci(repo, GITHUB_BASE_REF="main", GITHUB_OUTPUT=str(tmp_path / "no" / "such" / "dir" / "out.txt"))
    assert proc.returncode == 1, proc.stderr
    assert "GITHUB_OUTPUT" in proc.stderr


def test_the_ci_help_lists_no_config_option():
    proc = subprocess.run([sys.executable, str(SCRIPT), "ci", "--help"], capture_output=True, text=True)
    assert proc.returncode == 0 and "--range" in proc.stdout and "--strict" in proc.stdout
    assert "--config" not in proc.stdout and "--no-commands" not in proc.stdout
