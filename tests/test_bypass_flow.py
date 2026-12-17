"""The bypass report of `aigate-lite ci`: every commit of the range is checked for its `Aigate-Lite:` trailer. No trailer is
`gate.bypassed`, a trailer that does not match the commit is `gate.trailer_mismatch`; merges and squash commits are exempt;
a person's commit is a WARN, an AI-attributed one (or --strict) a FIX; the base of the range decides the configuration; a
trailer is a signal, never a pass: the content check is the same with and without one."""
import json
import re
import subprocess

import pytest

from conftest import aigate
from conftest import ROOT
from test_ci_command import clone_of
from trailer_helpers import (CLAUDE, CLEAN, EVAL, ci, ci_json, commit, config_blob, content_findings, env, install, lines_of,
                             long_function, message, ref_change_id, ref_trailer_hash, sha12, stage, topic, trailer_findings)

PERSON_NOTE = "no aigate-lite trailer"
RESTAMP = "git reset --soft HEAD^ && git commit -q -C HEAD@{1}"        # the re-stamp the rule's hint names: the change is checked again
ZEROS = "0" * 32


@pytest.fixture
def hooked(repo):
    install(repo)
    return repo


def unhooked(repo, msg, files=None, *flags):
    """A commit made without the hooks (what `git commit --no-verify` leaves)."""
    return commit(repo, msg, "--no-verify", *flags, files=files)


def only(data, rule):
    return [f for f in data["findings"] if f["rule"] == rule]


def forged(repo, verdict="pass", who="human", hashes=None, version=None):
    """A hand-typed trailer line with the right hash for the change staged right now (the reference copy of the algorithm)."""
    parent = repo.git("rev-parse", "HEAD").stdout.strip()
    good = ref_trailer_hash(config_blob(repo, "HEAD"), ref_change_id(repo, parent))
    return f"Aigate-Lite: {version or aigate.__version__} {verdict} {who} sha256:{','.join(hashes or [good])}"


# ---- the report itself -------------------------------------------------------------------------------------------------------

def test_a_range_made_through_the_hooks_has_no_trailer_finding(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    assert commit(hooked, "add b", files={"b.py": CLEAN}).returncode == 0
    data = ci_json(hooked)
    assert trailer_findings(data) == [] and data["verdict"] == "pass" and data["code"] == 0
    assert data["summary"]["trailers"] == {"commits": 2, "valid": 2, "bypassed": 0, "mismatch": 0, "exempt": 0,
                                           "bypassed_by": {}, "exempt_by": {"merge": 0, "squash": 0}, "unchecked": 0}


def test_no_verify_is_reported_for_that_commit_only(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    assert unhooked(hooked, "quick", {"b.py": CLEAN}).returncode == 0
    skipped = sha12(hooked)
    assert commit(hooked, "add c", files={"c.py": CLEAN}).returncode == 0
    data = ci_json(hooked)
    (found,) = trailer_findings(data)
    assert found["rule"] == "gate.bypassed" and found["action"] == "warn" and found["path"] == f"(commit {skipped})"
    assert found["line"] is None and PERSON_NOTE in found["message"] and "signal, not proof" in found["message"]
    assert "aigate-lite setup" in found["hint"] and "Nothing to fix if the content check passes" in found["hint"]
    assert data["verdict"] == "warn" and data["code"] == 0
    assert data["summary"]["trailers"]["commits"] == 3 and data["summary"]["trailers"]["bypassed"] == 1


def test_the_text_report_prints_the_finding_under_its_commit(hooked):
    topic(hooked)
    unhooked(hooked, "quick", {"a.py": CLEAN})
    proc = ci(hooked)
    assert f"(commit {sha12(hooked)})" in proc.stdout and "WARN" in proc.stdout and "gate.bypassed" in proc.stdout
    assert "aigate trailer on 0 of 1 commit" in proc.stdout.splitlines()[0]


def test_a_hand_typed_trailer_with_the_wrong_hash_is_a_mismatch(hooked):
    topic(hooked)
    line = f"Aigate-Lite: {aigate.__version__} pass human sha256:{ZEROS}"
    unhooked(hooked, f"typed by hand\n\n{line}", {"a.py": CLEAN})
    data = ci_json(hooked)
    (found,) = trailer_findings(data)
    assert found["rule"] == "gate.trailer_mismatch" and found["action"] == "warn" and found["path"] == f"(commit {sha12(hooked)})"
    assert "does not match" in found["message"] and "signal, not proof" in found["message"]
    assert "git reset --soft HEAD^ && git commit -C HEAD@{1}" in found["hint"] and "git rebase --exec" in found["hint"]


def test_a_person_gets_warn_and_an_ai_attributed_commit_gets_fix_in_the_same_range(hooked):
    topic(hooked)
    unhooked(hooked, "by a person", {"a.py": CLEAN})
    person = sha12(hooked)
    unhooked(hooked, f"by an agent\n\n{CLAUDE}", {"b.py": CLEAN})
    agent = sha12(hooked)
    data = ci_json(hooked)
    by_path = {f["path"]: f["action"] for f in only(data, "gate.bypassed")}
    assert by_path == {f"(commit {person})": "warn", f"(commit {agent})": "fix"}
    assert data["provenance"]["kind"] == "agent" and data["verdict"] == "fix" and data["code"] == 1


def test_a_range_of_persons_only_stays_a_warning(hooked):
    topic(hooked)
    unhooked(hooked, "one", {"a.py": CLEAN})
    unhooked(hooked, "two", {"b.py": CLEAN})
    data = ci_json(hooked)
    assert {f["action"] for f in only(data, "gate.bypassed")} == {"warn"} and data["verdict"] == "warn" and data["code"] == 0


def test_strict_makes_a_persons_bypass_a_fix(hooked):
    topic(hooked)
    unhooked(hooked, "one", {"a.py": CLEAN})
    plain, strict = ci_json(hooked), ci_json(hooked, "--strict")
    assert only(plain, "gate.bypassed")[0]["action"] == "warn" and only(strict, "gate.bypassed")[0]["action"] == "fix"
    assert strict["code"] == 1


def test_an_agent_variable_in_the_ci_job_makes_every_bypass_a_fix(hooked):
    topic(hooked)
    unhooked(hooked, "one", {"a.py": CLEAN})
    assert only(ci_json(hooked, AI_AGENT="my-agent"), "gate.bypassed")[0]["action"] == "fix"


def test_the_author_name_of_aider_attributes_the_commit_to_an_agent(hooked):
    topic(hooked)
    unhooked(hooked, "one", {"a.py": CLEAN}, "--author", "Dev (aider) <dev@example.com>")
    assert only(ci_json(hooked), "gate.bypassed")[0]["action"] == "fix"


def test_a_typed_agent_trailer_makes_a_mismatch_a_fix(hooked):
    topic(hooked)
    unhooked(hooked, f"typed\n\nAigate-Lite: {aigate.__version__} pass agent=claude-code sha256:{ZEROS}", {"a.py": CLEAN})
    (found,) = trailer_findings(ci_json(hooked))
    assert found["rule"] == "gate.trailer_mismatch" and found["action"] == "fix"


# ---- [rules] and the base configuration -----------------------------------------------------------------------------------------

def base_config(repo, body):
    repo.write(".aigate/lite.toml", "version = 1\n\n" + body)
    repo.commit("config")


@pytest.mark.parametrize("level", ["warn", "fix", "block", "off"])
def test_a_rules_entry_sets_the_level_for_a_person_and_an_ai_commit_alike(hooked, level):
    base_config(hooked, f'[rules]\n"gate.bypassed" = "{level}"\n"gate.trailer_mismatch" = "{level}"\n')
    topic(hooked)
    unhooked(hooked, "person", {"a.py": CLEAN})
    unhooked(hooked, f"agent\n\n{CLAUDE}", {"b.py": CLEAN})
    unhooked(hooked, f"mismatch\n\nAigate-Lite: {aigate.__version__} pass human sha256:{ZEROS}", {"c.py": CLEAN})
    data = ci_json(hooked)
    got = {f["action"] for f in trailer_findings(data)}
    assert got == (set() if level == "off" else {level}), got
    assert data["code"] == (1 if level in ("fix", "block") else 0)


def test_the_base_of_the_range_decides_so_a_pr_cannot_switch_the_report_off(hooked):
    topic(hooked)
    assert commit(hooked, "turn it off", files={".aigate/lite.toml": "version = 1\n\n[gate]\ntrailer = false\n"}).returncode == 0
    assert lines_of(message(hooked)) == []                       # the person's own hook honoured the switch in the worktree
    unhooked(hooked, "later", {"a.py": CLEAN})
    data = ci_json(hooked)
    assert len(only(data, "gate.bypassed")) == 2


def test_trailer_false_in_the_base_turns_the_whole_report_off(hooked):
    base_config(hooked, "[gate]\ntrailer = false\n")
    topic(hooked)
    unhooked(hooked, "one", {"a.py": CLEAN})
    data = ci_json(hooked)
    assert trailer_findings(data) == [] and "trailers" not in data.get("summary", {})
    assert "aigate trailer" not in ci(hooked).stdout


def test_a_trailer_exempt_value_that_is_not_known_is_a_config_problem(hooked):
    base_config(hooked, '[gate]\ntrailer_exempt = ["merge", "rebase"]\n')
    topic(hooked)
    unhooked(hooked, "one", {"a.py": CLEAN})
    data = ci_json(hooked)
    assert any("trailer_exempt" in f["message"] for f in only(data, "gate.config_invalid"))


# ---- merges, squash commits, rebases and the other ways a trailer goes stale ---------------------------------------------------------

def make_merge(repo, config=None):
    """main moves on; topic merges it; origin/main is the new main. Returns the merge commit."""
    if config:
        base_config(repo, config)
    topic(repo)
    assert commit(repo, "add a", files={"a.py": CLEAN}).returncode == 0
    repo.git("checkout", "-q", "main")
    repo.write("other.py", CLEAN)
    repo.commit("main moves")
    repo.git("checkout", "-q", "topic")
    repo.git("merge", "--no-edit", "-q", "main", env=env(repo))
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    return repo.git("rev-parse", "HEAD").stdout.strip()


def test_a_merge_commit_is_exempt(hooked):
    merge = make_merge(hooked)
    assert len(hooked.git("rev-list", "--merges", "-n1", merge).stdout.split()) == 1
    data = ci_json(hooked)
    assert trailer_findings(data) == [] and data["summary"]["trailers"]["exempt"] == 1
    assert data["summary"]["trailers"]["exempt_by"] == {"merge": 1, "squash": 0}
    assert "(1 merge exempt)" in ci(hooked).stdout.splitlines()[0]


def test_a_merge_commit_is_reported_when_merge_is_not_in_trailer_exempt(hooked):
    make_merge(hooked, '[gate]\ntrailer_exempt = ["squash"]\n')
    data = ci_json(hooked)
    assert [f["rule"] for f in trailer_findings(data)] == ["gate.bypassed"]


def test_the_github_pull_request_merge_commit_at_head_is_exempt(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    hooked.git("checkout", "-q", "--detach", "main")
    hooked.git("merge", "--no-ff", "-q", "-m", "Merge pull request", "topic", env=env(hooked))
    hooked.git("update-ref", "refs/remotes/origin/main", "main")
    data = ci_json(hooked)
    assert trailer_findings(data) == [] and data["summary"]["trailers"]["exempt"] == 1


SQUASH = ("squashed\n\n* one\n\nAigate-Lite: {v} pass human sha256:{a}\n\n* two\n\nAigate-Lite: {v} warn human sha256:{b}")


def squashed(repo):
    return SQUASH.format(v=aigate.__version__, a="3f9c2a61d84b07e5a1c6d92b4f08e37a", b="b81e5d03c7a94f26e0d3a58c19f7b642")


def test_a_commit_with_two_trailer_lines_is_a_squash_and_exempt(hooked):
    topic(hooked)
    unhooked(hooked, squashed(hooked), {"a.py": CLEAN})
    data = ci_json(hooked)
    assert trailer_findings(data) == [] and data["summary"]["trailers"]["exempt_by"] == {"merge": 0, "squash": 1}


def test_two_trailer_lines_are_a_mismatch_when_squash_is_not_exempt(hooked):
    base_config(hooked, '[gate]\ntrailer_exempt = ["merge"]\n')
    topic(hooked)
    unhooked(hooked, squashed(hooked), {"a.py": CLEAN})
    (found,) = trailer_findings(ci_json(hooked))
    assert found["rule"] == "gate.trailer_mismatch" and "more than one trailer" in found["message"]


def test_a_squash_commit_with_one_line_is_judged_like_any_commit(hooked):
    topic(hooked)
    unhooked(hooked, f"squashed\n\nAigate-Lite: {aigate.__version__} pass human sha256:{'a' * 32}", {"a.py": CLEAN})
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.trailer_mismatch"]


def test_a_clean_rebase_keeps_a_valid_trailer_even_next_to_an_edit_upstream(hooked):
    lib = "".join(f"def f{i}():\n    return {i}\n\n\n" for i in range(12))
    hooked.write("lib.py", lib)
    hooked.commit("lib")
    topic(hooked)
    assert commit(hooked, "tune f9", files={"lib.py": lib.replace("return 9", "return 90")}).returncode == 0
    hooked.git("checkout", "-q", "main")
    hooked.write("lib.py", lib.replace("return 8", "return 80"))
    hooked.commit("main edits f8")
    hooked.git("checkout", "-q", "topic")
    assert hooked.git("rebase", "main", env=env(hooked), check=False).returncode == 0
    hooked.git("update-ref", "refs/remotes/origin/main", "main")
    assert trailer_findings(ci_json(hooked)) == []


def test_a_cherry_pick_to_another_base_keeps_a_valid_trailer(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    sha = hooked.git("rev-parse", "HEAD").stdout.strip()
    hooked.git("checkout", "-q", "main")
    hooked.write("elsewhere.py", CLEAN)
    hooked.commit("elsewhere")
    hooked.git("update-ref", "refs/remotes/origin/main", "main")
    hooked.git("checkout", "-q", "-b", "pick")
    assert hooked.git("cherry-pick", "-x", sha, env=env(hooked), check=False).returncode == 0
    assert trailer_findings(ci_json(hooked)) == []


def test_a_rebase_onto_a_base_with_another_config_is_a_mismatch_and_a_restamp_fixes_it(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    hooked.git("checkout", "-q", "main")
    base_config(hooked, "[limits]\nfunction_lines = 80\n")
    hooked.git("checkout", "-q", "topic")
    assert hooked.git("rebase", "main", env=env(hooked), check=False).returncode == 0
    hooked.git("update-ref", "refs/remotes/origin/main", "main")
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.trailer_mismatch"]
    restamp = hooked.git("rebase", "--exec", RESTAMP, "main", env=env(hooked), check=False)
    assert restamp.returncode == 0, restamp.stdout + restamp.stderr
    assert trailer_findings(ci_json(hooked)) == []


def test_a_revert_made_without_hooks_is_reported_as_bypassed(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    hooked.git("revert", "--no-edit", "HEAD", env=env(hooked))
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.bypassed"]


def test_a_fixup_squashed_into_its_target_leaves_the_target_with_a_stale_trailer(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    assert commit(hooked, "add b", files={"b.py": CLEAN}).returncode == 0
    stage(hooked, {"a.py": CLEAN + "\n\ndef more():\n    return 2\n"})
    target = hooked.git("rev-parse", "HEAD~1").stdout.strip()
    assert hooked.git("commit", "-q", "--fixup", target, env=env(hooked), check=False).returncode == 0
    squash = hooked.git("rebase", "-i", "--autosquash", "main", env=env(hooked, GIT_SEQUENCE_EDITOR="true"), check=False)
    assert squash.returncode == 0, squash.stderr
    found = trailer_findings(ci_json(hooked))
    assert [f["rule"] for f in found] == ["gate.trailer_mismatch"]


def test_a_reset_author_amend_is_a_mismatch_that_the_documented_restamp_fixes(hooked):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}, GIT_AUTHOR_DATE="2020-01-01T00:00:00+0000").returncode == 0
    assert hooked.git("commit", "-q", "--amend", "--no-edit", "--reset-author", env=env(hooked), check=False).returncode == 0
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.trailer_mismatch"]
    assert hooked.git("reset", "-q", "--soft", "HEAD^", env=env(hooked)).returncode == 0
    assert hooked.git("commit", "-q", "-C", "HEAD@{1}", env=env(hooked), check=False).returncode == 0       # the documented re-stamp
    assert trailer_findings(ci_json(hooked)) == []


# ---- the version, the label and the shape of the line --------------------------------------------------------------------------------

@pytest.mark.parametrize("version", ["0.0.1", "0.8.9", "9.9.9", "1.0.0rc1"])
def test_the_version_field_is_not_part_of_the_check(hooked, version):
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    old = lines_of(message(hooked))[0]
    new = old.replace(aigate.__version__, version, 1)
    assert hooked.git("commit", "-q", "--amend", "--no-verify", "-m", message(hooked).replace(old, new).strip(), env=env(hooked)).returncode == 0
    assert version in message(hooked) and trailer_findings(ci_json(hooked)) == []


@pytest.mark.parametrize("label", ["md5", "sha512", "sha1", "blake3"])
def test_an_unknown_hash_label_is_a_mismatch_never_a_pass(hooked, label):
    topic(hooked)
    unhooked(hooked, f"typed\n\nAigate-Lite: {aigate.__version__} pass human {label}:{'a' * 32}", {"a.py": CLEAN})
    (found,) = trailer_findings(ci_json(hooked))
    assert found["rule"] == "gate.trailer_mismatch" and "cannot be checked by this version" in found["message"]


@pytest.mark.parametrize("line", [
    "Aigate-Lite: 0.8.0 fix human sha256:" + "a" * 32, "Aigate-Lite: 0.8.0 pass human sha256:" + "a" * 20,
    "aigate-lite: 0.8.0 pass human sha256:" + "a" * 32,
])
def test_a_line_outside_the_grammar_is_a_mismatch(hooked, line):
    topic(hooked)
    unhooked(hooked, f"typed\n\n{line}", {"a.py": CLEAN})
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.trailer_mismatch"]


@pytest.mark.parametrize("line", ["Aigate-Lite: pass human sha256:" + "a" * 32, "Aigate-Lite:", "Aigate-Lite: ok"])
def test_a_line_without_the_shape_of_a_trailer_is_just_text_and_the_commit_is_bypassed(hooked, line):
    topic(hooked)
    unhooked(hooked, f"typed\n\n{line}", {"a.py": CLEAN})
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.bypassed"]


def test_a_human_trailer_next_to_an_ai_co_author_line_is_a_mismatch_even_with_the_right_hash(hooked):
    topic(hooked)
    stage(hooked, {"a.py": CLEAN})
    line = forged(hooked)
    assert hooked.git("commit", "-q", "--no-verify", "-m", f"typed\n\n{CLAUDE}\n{line}", env=env(hooked)).returncode == 0
    (found,) = trailer_findings(ci_json(hooked))
    assert found["rule"] == "gate.trailer_mismatch" and found["action"] == "fix" and "names an AI" in found["message"]


# ---- the configuration blob the hash covers -------------------------------------------------------------------------------------------

def test_an_uncommitted_config_edit_at_commit_time_shows_as_a_mismatch(hooked):
    base_config(hooked, "[limits]\nfunction_lines = 70\n")
    topic(hooked)
    hooked.write(".aigate/lite.toml", "version = 1\n\n[limits]\nfunction_lines = 71\n")         # edited, never staged
    hooked.write("a.py", CLEAN)
    hooked.git("add", "a.py")
    assert hooked.git("commit", "-q", "-m", "add a", env=env(hooked), check=False).returncode == 0
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.trailer_mismatch"]


def test_a_persons_committed_config_change_is_valid(hooked):
    topic(hooked)
    proc = commit(hooked, "add a and tune", files={".aigate/lite.toml": "version = 1\n\n[limits]\nfunction_lines = 71\n", "a.py": CLEAN})
    assert proc.returncode == 0, proc.stderr
    assert trailer_findings(ci_json(hooked)) == []


@pytest.mark.parametrize("who, expected", [("human", []), ("agent=claude-code", ["gate.trailer_mismatch"])])
def test_the_commits_own_config_blob_is_accepted_for_a_person_only(hooked, who, expected):
    topic(hooked)
    stage(hooked, {".aigate/lite.toml": "version = 1\n\n[limits]\nfunction_lines = 71\n", "a.py": CLEAN})
    own = hooked.git("rev-parse", ":.aigate/lite.toml").stdout.strip()
    parent = hooked.git("rev-parse", "HEAD").stdout.strip()
    good = ref_trailer_hash(own, ref_change_id(hooked, parent))
    line = f"Aigate-Lite: {aigate.__version__} pass {who} sha256:{good}"
    assert hooked.git("commit", "-q", "--no-verify", "-m", f"typed\n\n{line}", env=env(hooked)).returncode == 0
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == expected


# ---- a trailer is a signal, not proof -----------------------------------------------------------------------------------------------------

def test_a_forged_trailer_with_the_correct_hash_is_accepted_signal_not_proof(hooked):
    topic(hooked)
    stage(hooked, {"bad.py": EVAL})
    line = forged(hooked)
    assert hooked.git("commit", "-q", "--no-verify", "-m", f"forged\n\n{line}", env=env(hooked)).returncode == 0
    data = ci_json(hooked)
    assert trailer_findings(data) == []                           # nothing can tell it from the hook's own line ...
    assert any(f["rule"] == "security.eval" for f in data["findings"]) and data["code"] == 1     # ... so the content check decides


def test_the_content_findings_are_the_same_with_and_without_a_typed_trailer(hooked):
    topic(hooked)
    unhooked(hooked, "plain", {"bad.py": EVAL, "long.py": long_function()})
    plain = ci_json(hooked)
    hooked.git("checkout", "-q", "-b", "typed", "main")
    stage(hooked, {"bad.py": EVAL, "long.py": long_function()})
    line = forged(hooked)
    assert hooked.git("commit", "-q", "--no-verify", "-m", f"typed\n\n{line}", env=env(hooked)).returncode == 0
    typed = ci_json(hooked)
    assert content_findings(plain) == content_findings(typed) and plain["code"] == typed["code"] == 1


def test_an_agent_trailer_can_only_make_the_range_stricter(hooked):
    topic(hooked)
    unhooked(hooked, "plain", {"long.py": long_function(), "bad.py": EVAL})
    plain = ci_json(hooked)
    hooked.git("checkout", "-q", "-b", "claimed", "main")
    stage(hooked, {"long.py": long_function(), "bad.py": EVAL})
    line = f"Aigate-Lite: {aigate.__version__} pass agent=claude-code sha256:{ZEROS}"
    assert hooked.git("commit", "-q", "--no-verify", "-m", f"claimed\n\n{line}", env=env(hooked)).returncode == 0
    claimed = ci_json(hooked)
    rank = {"warn": 1, "fix": 2, "block": 3}

    def keyed(data):
        return {(f["rule"], f["path"], f["line"]): rank[f["action"]] for f in data["findings"]
                if f["rule"] not in ("gate.bypassed", "gate.trailer_mismatch")}

    base, now = keyed(plain), keyed(claimed)
    assert set(now) >= set(base) and all(now[k] >= v for k, v in base.items())
    assert claimed["provenance"]["kind"] == "agent" and any(k[0] == "size.function_length" for k in now)
    assert not any(k[0] == "size.function_length" for k in base)


def test_a_baseline_cannot_hide_a_bypass_finding():
    doc = json.dumps({"version": 1, "entries": [{"rule": "gate.bypassed", "path": "(commit abc)", "fingerprint": "x"},
                                                {"rule": "gate.trailer_mismatch", "path": "(commit abc)", "fingerprint": "y"},
                                                {"rule": "code.todo", "path": "a.py", "fingerprint": "z"}]})

    class Repo:
        def read(self, spec):
            return doc.encode()
    entries, _ = aigate.load_baseline(Repo(), "abc")
    assert entries == {("code.todo", "a.py", "z")}
    for rule in ("gate.bypassed", "gate.trailer_mismatch"):
        assert aigate.RULES[rule].action == "fix" and rule.startswith(aigate.BASELINE_NEVER)


def test_a_missing_hook_and_a_bypass_flag_all_show_up_in_ci(hooked, tmp_path):
    topic(hooked)
    (hooked.path / ".git" / "hooks" / "commit-msg").unlink()                       # hook removed
    (hooked.path / ".git" / "aigate" / "installed").unlink()                       # and its record: alone, the pre-commit hook would
                                                                                   # report the missing hook and stop this commit
    assert commit(hooked, "no hook", files={"a.py": CLEAN}).returncode == 0
    gone = sha12(hooked)
    empty = tmp_path / "empty-hooks"
    empty.mkdir()
    assert hooked.git("-c", f"core.hooksPath={empty.as_posix()}", "commit", "-q", "--allow-empty", "-m", "elsewhere", env=env(hooked)).returncode == 0
    elsewhere = sha12(hooked)
    assert hooked.git("commit", "-q", "-n", "--allow-empty", "-m", "short flag", env=env(hooked)).returncode == 0
    flagged = sha12(hooked)
    got = {f["path"] for f in only(ci_json(hooked), "gate.bypassed")}
    assert got == {f"(commit {gone})", f"(commit {elsewhere})", f"(commit {flagged})"}


def test_an_ai_attributed_commit_without_the_hooks_is_a_fix_for_every_way_of_skipping(hooked, tmp_path):
    topic(hooked)
    assert hooked.git("commit", "-q", "-n", "--allow-empty", "-m", f"short flag\n\n{CLAUDE}", env=env(hooked)).returncode == 0
    assert hooked.git("commit", "-q", "--no-verify", "--allow-empty", "-m", f"long flag\n\n{CLAUDE}", env=env(hooked)).returncode == 0
    found = only(ci_json(hooked), "gate.bypassed")
    assert len(found) == 2 and {f["action"] for f in found} == {"fix"}


# ---- output: the source line, --summary, JSON, github and sarif --------------------------------------------------------------------------

def test_the_source_line_counts_the_commits_with_a_valid_trailer(hooked):
    make_merge(hooked)
    unhooked(hooked, "after the merge", {"z.py": CLEAN})
    hooked.git("update-ref", "refs/remotes/origin/main", "main")
    first = ci(hooked).stdout.splitlines()[0]
    assert "aigate trailer on 1 of 3 commits (1 merge exempt)" in first, first


def test_summary_counts_bypasses_by_attribution_and_never_by_name(hooked):
    topic(hooked)
    assert commit(hooked, "ok", files={"ok.py": CLEAN}).returncode == 0
    unhooked(hooked, "person", {"a.py": CLEAN})
    unhooked(hooked, f"agent\n\n{CLAUDE}", {"b.py": CLEAN})
    text = ci(hooked, "--summary").stdout
    assert "bypassed 2 (person 1, claude 1)" in text and "trailer mismatch 0" in text and "exempt: merge 0, squash 0" in text
    assert "Dev" not in next(ln for ln in text.splitlines() if "bypassed 2" in ln)
    data = ci_json(hooked, "--summary")
    assert data["summary"]["trailers"]["bypassed_by"] == {"person": 1, "claude": 1} and "by_rule" in data["summary"]


def test_the_github_and_sarif_formats_render_the_commit_like_a_gate_finding(hooked):
    topic(hooked)
    unhooked(hooked, "one", {"a.py": CLEAN})
    github = ci(hooked, "--format", "github").stdout
    line = next(ln for ln in github.splitlines() if "gate.bypassed" in ln)
    assert line.startswith("::warning title=gate.bypassed::") and "file=" not in line
    sarif = json.loads(ci(hooked, "--format", "sarif").stdout)
    assert any(r["ruleId"] == "gate.bypassed" for r in sarif["runs"][0]["results"])


def fast_import(repo, messages):
    """A topic branch of `len(messages)` commits made without the hooks (one file each), the first message for the oldest."""
    stream = []
    for i, msg in enumerate(messages, 1):
        data = f"x = {i}\n"
        parent = "from refs/heads/topic^0\n" if i == 1 else ""
        stream.append(f"commit refs/heads/topic\ncommitter Dev <dev@example.com> {1_700_000_000 + i} +0000\n"
                      f"data {len(msg.encode())}\n{msg}\n{parent}M 100644 inline f{i}.txt\ndata {len(data)}\n{data}\n")
    subprocess.run(["git", "fast-import", "--quiet", "--force"], cwd=repo.path, input="".join(stream).encode(), check=True,
                   capture_output=True, env=env(repo))
    repo.git("reset", "-q", "--hard", "topic")


def test_over_three_hundred_commits_the_newest_are_checked_and_the_rest_is_one_finding(hooked):
    topic(hooked)
    fast_import(hooked, [f"c{i % 10}" for i in range(301)])
    data = ci_json(hooked)
    assert any("300 of 301" in n for n in data["notes"]), data["notes"]
    commits = [f for f in only(data, "gate.bypassed") if f["path"].startswith("(commit ")]
    rest = [f for f in only(data, "gate.bypassed") if f["path"] == "(range)"]
    assert len(commits) == 300 and len(rest) == 1 and "1 older commit" in rest[0]["message"], [f["path"] for f in only(data, "gate.bypassed")][-3:]
    assert rest[0]["action"] == "warn" and data["summary"]["trailers"]["commits"] == 301 and data["summary"]["trailers"]["unchecked"] == 1


def test_an_ai_coauthored_unchecked_commit_beyond_the_cap_is_a_fix(hooked):
    topic(hooked)
    fast_import(hooked, [f"old one\n\n{CLAUDE}"] + [f"c{i % 10}" for i in range(300)])
    data = ci_json(hooked)
    (rest,) = [f for f in only(data, "gate.bypassed") if f["path"] == "(range)"]
    assert rest["action"] == "fix" and data["code"] == 1 and "1 older commit" in rest["message"]
    assert "1 not checked" in ci(hooked).stdout.splitlines()[0]


def test_within_the_cap_there_is_no_range_finding(hooked):
    topic(hooked)
    fast_import(hooked, ["one", "two"])
    data = ci_json(hooked)
    assert not [f for f in only(data, "gate.bypassed") if f["path"] == "(range)"] and data["summary"]["trailers"]["unchecked"] == 0


# ---- review fixes: the squash exemption has bounds -------------------------------------------------------------------------------

LINE = "Aigate-Lite: {v} pass {who} sha256:{h}"


def lines(*pairs):
    return "\n\n".join(LINE.format(v=aigate.__version__, who=who, h=h) for who, h in pairs)


def test_an_ai_coauthored_commit_with_two_junk_human_lines_is_not_exempt(hooked):
    topic(hooked)
    unhooked(hooked, f"x\n\n{CLAUDE}\n\n" + lines(("human", "a" * 32), ("human", "a" * 32)), {"a.py": CLEAN})
    data = ci_json(hooked)
    (found,) = trailer_findings(data)
    assert found["rule"] == "gate.trailer_mismatch" and found["action"] == "fix"
    assert data["summary"]["trailers"]["exempt_by"]["squash"] == 0


def test_two_lines_with_the_same_hash_are_not_a_squash(hooked):
    topic(hooked)
    unhooked(hooked, "x\n\n" + lines(("human", "a" * 32), ("human", "a" * 32)), {"a.py": CLEAN})
    data = ci_json(hooked)
    assert [f["rule"] for f in trailer_findings(data)] == ["gate.trailer_mismatch"]


def test_an_ai_coauthored_commit_is_not_a_squash_even_with_distinct_lines(hooked):
    topic(hooked)
    unhooked(hooked, f"x\n\n{CLAUDE}\n\n" + lines(("human", "a" * 32), ("agent", "b" * 32)), {"a.py": CLEAN})
    (found,) = trailer_findings(ci_json(hooked))
    assert found["rule"] == "gate.trailer_mismatch" and found["action"] == "fix"


@pytest.mark.parametrize("who", ["person", "agent"])
def test_two_agent_trailer_lines_are_not_a_squash_exemption(hooked, who):
    extra = {"CLAUDECODE": "1"} if who == "agent" else {}
    topic(hooked)
    unhooked(hooked, "x\n\n" + lines(("agent=claude-code", "a" * 32), ("agent", "b" * 32)), {"a.py": CLEAN})
    data = ci_json(hooked, **extra)
    (found,) = trailer_findings(data)
    assert found["rule"] == "gate.trailer_mismatch" and found["action"] == "fix"
    assert data["summary"]["trailers"]["exempt_by"]["squash"] == 0


def test_a_line_that_is_malformed_makes_the_whole_squash_a_mismatch(hooked):
    topic(hooked)
    unhooked(hooked, "x\n\n" + lines(("human", "a" * 32)) + f"\n\nAigate-Lite: {aigate.__version__} pass human sha256:zz", {"a.py": CLEAN})
    assert [f["rule"] for f in trailer_findings(ci_json(hooked))] == ["gate.trailer_mismatch"]


# ---- review fixes: only a full trailer shape counts, never the subject ---------------------------------------------------------------

@pytest.mark.parametrize("msg", ["aigate-lite: bump vendored copy", "aigate-lite: fix the parser\n\nLonger body here.",
                                 "feat: x\n\naigate-lite: a note in the body"])
def test_text_that_only_starts_like_the_tool_is_not_read_as_a_trailer(hooked, msg):
    topic(hooked)
    unhooked(hooked, msg, {"a.py": CLEAN})
    (found,) = trailer_findings(ci_json(hooked))
    assert found["rule"] == "gate.bypassed" and "not in the trailer format" not in found["message"]


# ---- review fixes: the AI check for `human` reads the commit's author and committer too ------------------------------------------------

def test_a_human_trailer_on_a_commit_by_an_aider_author_is_a_mismatch(hooked):
    topic(hooked)
    stage(hooked, {"a.py": CLEAN})
    line = forged(hooked)
    assert hooked.git("commit", "-q", "--no-verify", "-m", f"x\n\n{line}",
                      env=env(hooked, GIT_AUTHOR_NAME="Dev (aider)", GIT_AUTHOR_EMAIL="dev@example.com"), check=False).returncode == 0
    (found,) = trailer_findings(ci_json(hooked))
    assert found["rule"] == "gate.trailer_mismatch" and found["action"] == "fix" and "human" in found["message"]


def test_the_documentation_says_a_trailer_is_a_signal_not_proof():
    for rel in ("README.md", "docs/CI.md", "docs/CONTRACT.md", "docs/AI_AGENTS.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert re.search(r"signal,? not (a )?proof", text, re.I), rel


# ---- review fixes: a shallow clone's boundary commit is judged against its real parent ----------------------------------------------------

def stamped_pull_request_origin(repo):
    """main holds m1; the pull request branch holds f1 with a correct trailer; `pr-merge` merges them like refs/pull/N/merge."""
    repo.write("m.txt", "1\n")
    repo.commit("m1")
    repo.git("checkout", "-q", "-b", "feature")
    stage(repo, {"a.py": CLEAN})
    line = forged(repo)
    assert repo.git("commit", "-q", "--no-verify", "-m", f"f1\n\n{line}", env=env(repo), check=False).returncode == 0
    repo.git("checkout", "-q", "main")
    repo.git("checkout", "-q", "-b", "pr-merge")
    repo.git("merge", "-q", "--no-ff", "-m", "merge", "feature")
    repo.git("checkout", "-q", "main")


def test_a_depth_2_checkout_judges_the_boundary_commit_against_its_real_parent(repo, tmp_path):
    stamped_pull_request_origin(repo)
    clone = clone_of(repo, tmp_path / "c2", "--depth", "2", "--branch", "pr-merge", repo=repo)
    clone.git("fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
    proc = clone.run("ci", "--offline", "--format", "json", env=env(repo, GITHUB_BASE_REF="main"))
    assert proc.returncode == 0, proc.stderr + proc.stdout
    data = json.loads(proc.stdout)
    assert trailer_findings(data) == [] and data["summary"]["trailers"]["valid"] == 1 and data["summary"]["trailers"]["exempt"] == 1


def test_the_shallow_boundary_still_reports_a_commit_that_has_no_trailer(repo, tmp_path):
    repo.write("m.txt", "1\n")
    repo.commit("m1")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("a.py", CLEAN)
    repo.commit("f1")
    repo.git("checkout", "-q", "main")
    repo.git("checkout", "-q", "-b", "pr-merge")
    repo.git("merge", "-q", "--no-ff", "-m", "merge", "feature")
    repo.git("checkout", "-q", "main")
    clone = clone_of(repo, tmp_path / "c2", "--depth", "2", "--branch", "pr-merge", repo=repo)
    clone.git("fetch", "-q", "--depth", "1", "origin", "main:refs/remotes/origin/main")
    data = json.loads(clone.run("ci", "--offline", "--format", "json", env=env(repo, GITHUB_BASE_REF="main")).stdout)
    assert [f["rule"] for f in trailer_findings(data)] == ["gate.bypassed"]


def test_the_real_parents_of_a_shallow_commit_are_read_from_the_commit_object(repo, tmp_path):
    stamped_pull_request_origin(repo)
    clone = clone_of(repo, tmp_path / "c1", "--depth", "1", "--branch", "pr-merge", repo=repo)
    head = clone.git("rev-parse", "HEAD").stdout.strip()
    assert clone.git("log", "-1", "--format=%P").stdout.strip() == ""                     # git hides them in a shallow clone
    found = aigate.real_parents(aigate.Repo.discover(str(clone.path)), head)
    assert len(found) == 2 and all(len(p) == 40 for p in found)
