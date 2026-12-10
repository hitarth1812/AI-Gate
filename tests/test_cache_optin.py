import json
import os
import shutil
import subprocess
import sys

from conftest import SCRIPT, find

CLEAN = "import json\n\n\ndef dump(x):\n    return json.dumps(x)\n"


def twice(repo, *args, command="check"):
    """Run the same command twice; return (second result, second run's profile counters)."""
    out = None
    env = {k: v for k, v in repo.env.items() if k not in ("CI", "GITHUB_ACTIONS")}      # "audit" is off on a CI runner
    for _ in range(2):
        proc = subprocess.run([sys.executable, str(SCRIPT), command, "--format", "json", *args], cwd=repo.path,
                              env={**env, "AIGATE_PROFILE": "1"}, text=True, capture_output=True)
        assert proc.returncode in (0, 1), proc.stderr
        line = [ln for ln in proc.stderr.splitlines() if ln.startswith("aigate-profile: ")][0]
        out = json.loads(proc.stdout), json.loads(line[len("aigate-profile: "):])
    return out


def cache_file(repo):
    """Where the result cache keeps its entries (a folder of shards since the cache became sharded)."""
    return os.path.join(repo.env["AIGATE_CACHE_DIR"], "results-v3")


def staged_clean(repo, config=None):
    if config is not None:
        repo.write(".aigate/lite.toml", config)
    repo.write("app/ok.py", CLEAN)
    repo.add()


def test_result_cache_is_off_by_default(repo):
    staged_clean(repo)
    res, prof = twice(repo)
    assert res["verdict"] == "pass" and prof.get("cache_hits", 0) == 0 and not os.path.exists(cache_file(repo))


def test_result_cache_is_off_by_default_for_an_audit_too(repo):
    staged_clean(repo)
    repo.commit("clean")
    for command, extra in (("check", ["--all"]), ("audit", [])):
        res, prof = twice(repo, *extra, command=command)
        assert res["verdict"] == "pass" and prof.get("cache_hits", 0) == 0 and not os.path.exists(cache_file(repo)), command


def test_cache_flag_turns_it_on(repo):
    staged_clean(repo)
    res, prof = twice(repo, "--cache")
    assert res["verdict"] == "pass" and prof["cache_hits"] >= 1 and os.path.exists(cache_file(repo))


def test_config_key_turns_it_on(repo):
    staged_clean(repo, "[gate]\ncache = true\n")
    res, prof = twice(repo)
    assert prof["cache_hits"] >= 1 and not find(res, "gate.config_invalid")


def test_config_audit_turns_it_on_for_an_audit_only(repo):
    staged_clean(repo, '[gate]\ncache = "audit"\n')
    staged_res, staged = twice(repo)
    assert staged.get("cache_hits", 0) == 0 and not os.path.exists(cache_file(repo))        # the commit hook is not an audit
    assert not find(staged_res, "gate.config_invalid")
    repo.commit("clean")
    for command, extra in (("check", ["--all"]), ("audit", [])):
        shutil.rmtree(repo.env["AIGATE_CACHE_DIR"], ignore_errors=True)
        res, prof = twice(repo, *extra, command=command)
        assert prof["cache_hits"] >= 1 and os.path.exists(cache_file(repo)) and not find(res, "gate.config_invalid"), command
    assert twice(repo, "--all", "--no-cache", command="check")[1].get("cache_hits", 0) == 0     # --no-cache still wins


def test_config_audit_is_off_on_a_ci_runner(repo):
    staged_clean(repo, '[gate]\ncache = "audit"\n')
    repo.commit("clean")
    env = {**repo.env, "CI": "true", "AIGATE_PROFILE": "1"}
    proc = subprocess.run([sys.executable, str(SCRIPT), "audit", "--format", "json"], cwd=repo.path, env=env, text=True,
                          capture_output=True)
    assert proc.returncode in (0, 1), proc.stderr
    assert "cache_hits" not in proc.stderr and not os.path.exists(cache_file(repo))


def test_config_false_is_the_default_and_the_flag_still_wins(repo):
    staged_clean(repo, "[gate]\ncache = false\n")
    assert twice(repo)[1].get("cache_hits", 0) == 0 and not os.path.exists(cache_file(repo))
    assert twice(repo, "--cache")[1]["cache_hits"] >= 1


def test_no_cache_beats_flag_and_config(repo):
    staged_clean(repo, "[gate]\ncache = true\n")
    _, prof = twice(repo, "--cache", "--no-cache")
    assert prof.get("cache_hits", 0) == 0 and not os.path.exists(cache_file(repo))


def test_non_boolean_config_value_is_reported_and_leaves_it_off(repo):
    staged_clean(repo, '[gate]\ncache = "yes"\n')
    res, prof = twice(repo)
    # "audit" is the one string that is accepted, so the message names it too
    assert [f["message"] for f in find(res, "gate.config_invalid")] == ['gate.cache must be true, false or "audit"']
    assert prof.get("cache_hits", 0) == 0 and not os.path.exists(cache_file(repo))
