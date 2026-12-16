"""The check trailer: the commit-msg hook stamps one `Aigate-Lite:` line on a commit whose pre-commit check passed for exactly
that staged change. Real git, real hooks. Covers the marker that hands the verdict from pre-commit to commit-msg (bound to HEAD
and the index tree, per worktree, consumed once), the message handling, the hash (change id v1 + config blob), amend, the git
operations table, the three hook modes, chaining of a foreign commit-msg hook, and a commit message that names an AI."""
import json
import os
import stat
import subprocess
import sys

import pytest

from conftest import GitRepo, aigate
from test_hooks import SH, needs_sh
from trailer_helpers import (BREAKPOINT, CLAUDE, CLEAN, EVAL, TODO, ci_json, commit, config_blob, env, expected_hash, index_binding,
                             git_dir, install, lines_of, marker, message, parse, ref_change_id, ref_digest,
                             ref_trailer_hash, stage, the_trailer, topic, trailer_findings, write_marker, check_commit_msg)

WORKFLOW = {".github/workflows/ci.yml": "name: ci\n"}


@pytest.fixture
def hooked(repo):
    install(repo)
    return repo


def valid_in_ci(repo):
    """`aigate-lite ci` over main..HEAD (main is what origin/main names): no bypass and no mismatch finding."""
    on_main = repo.git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == "main"
    base = repo.git("rev-list", "--max-parents=0", "HEAD").stdout.split()[0] if on_main else "main"
    repo.git("update-ref", "refs/remotes/origin/main", base)
    data = ci_json(repo)
    assert trailer_findings(data) == [], trailer_findings(data)
    return data


# ---- trailer grammar and the pure helpers -------------------------------------------------------------------------------

def test_the_trailer_line_has_the_documented_grammar():
    h = "ab" * 16
    assert aigate.trailer_line("pass", "human", [h]) == f"Aigate-Lite: {aigate.__version__} pass human sha256:{h}"
    assert aigate.trailer_line("warn", "agent=claude-code", [h, h[::-1]]) == \
        f"Aigate-Lite: {aigate.__version__} warn agent=claude-code sha256:{h},{h[::-1]}"
    assert aigate.parse_trailer(f"Aigate-Lite: 9.9.9rc1 pass agent sha256:{h}") == \
        {"version": "9.9.9rc1", "verdict": "pass", "who": "agent", "algorithm": "sha256", "hashes": [h]}


@pytest.mark.parametrize("line", [
    "Aigate-Lite: 0.9.0 fix human sha256:" + "a" * 32,                 # only pass and warn exist
    "Aigate-Lite: 0.9.0 pass human sha256:" + "a" * 31,                # 32 hex exactly
    "Aigate-Lite: 0.9.0 pass human sha256:" + "A" * 32,                # lower case hex
    "Aigate-Lite: 0.9.0 pass robot sha256:" + "a" * 32,
    "Aigate-Lite: 0.9.0 pass agent=Claude sha256:" + "a" * 32,
    "Aigate-Lite: 0.9.0 pass agent=" + "a" * 33 + " sha256:" + "a" * 32,
    "Aigate-Lite: 0.9.0 pass human sha256:" + "a" * 32 + "," + "b" * 32 + "," + "c" * 32,    # at most two hashes
    "Aigate-Lite: 0.9 pass human sha256:" + "a" * 32,
    "aigate-lite: 0.9.0 pass human sha256:" + "a" * 32,
    "Aigate-Lite: 0.9.0 pass human sha256:" + "a" * 32 + " ",
    "Aigate-Lite: 0.9.0 pass human sha256:" + "a" * 32 + "\r",
])
def test_a_line_outside_the_grammar_is_not_a_trailer(line):
    assert aigate.parse_trailer(line) is None


@pytest.mark.parametrize("label", ["md5", "sha512", "sha1", "blake2"])
def test_an_unknown_label_parses_but_never_counts_as_a_hash_of_this_version(label):
    got = aigate.parse_trailer(f"Aigate-Lite: 0.9.0 pass human {label}:" + "a" * 32)
    assert got is None or got["algorithm"] == label                   # never read as sha256


def test_change_id_v1_golden_vector():
    lines = [
        b"diff --git a/b.txt b/b.txt\n", b"new file mode 100644\n",
        b"index 0000000000000000000000000000000000000000..e69de29bb2d1d6434b8b29ae775ad8c2e48c5391\n",
        b"diff --git a/a.py b/a.py\n", b"index 1111111111111111111111111111111111111111..2222222222222222222222222222222222222222 100644\n",
        b"--- a/a.py\n", b"+++ b/a.py\n", b"@@ -1,2 +1,2 @@ def f():\n", b"-x = 1\n", b"+x = 2\n", b"@@ -9,0 +10 @@\n",
        b"+--- not a header\n", b"\\ No newline at end of file\n",
        b"diff --git a/tool.sh b/tool.sh\n", b"old mode 100644\n", b"new mode 100755\n",
    ]
    assert aigate.change_digest(iter(lines)) == ref_digest(lines) == \
        "0d2ad26d0631fe34d1c2510e48d2bd82c5fe91c348151543f920a0e93a2a6561"
    moved = [ln.replace(b"@@ -1,2 +1,2 @@ def f():", b"@@ -40,2 +41,2 @@ class K:").replace(b"1" * 40, b"3" * 40) for ln in lines]
    assert aigate.change_digest(iter(moved)) == aigate.change_digest(iter(lines))        # line numbers and blob ids do not count
    assert aigate.change_digest(iter(lines[13:] + lines[3:13] + lines[:3])) == aigate.change_digest(iter(lines))   # order of files
    assert aigate.change_digest(iter([])) == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    assert aigate.trailer_hash("none", aigate.change_digest(iter(lines))) == "e597db6afc9e6b3daeea9d8c8009de9b"
    assert aigate.trailer_hash("0123456789abcdef0123456789abcdef01234567", aigate.change_digest(iter(lines))) == \
        ref_trailer_hash("0123456789abcdef0123456789abcdef01234567", aigate.change_digest(iter(lines)))


def test_a_different_change_or_config_is_a_different_hash():
    base = [b"diff --git a/a b/a\n", b"@@ -1 +1 @@\n", b"-x\n", b"+y\n"]
    other = [b"diff --git a/a b/a\n", b"@@ -1 +1 @@\n", b"-x\n", b"+z\n"]
    assert aigate.change_digest(iter(base)) != aigate.change_digest(iter(other))
    assert aigate.trailer_hash("none", "0" * 64) != aigate.trailer_hash("1" * 40, "0" * 64)


@pytest.mark.parametrize("value, who", [
    ("my-bot", "agent=my-bot"), ("Claude-Code", "agent=claude-code"), ("my bot", "agent"), ("/home/alice/bot", "agent"),
    ("C:\\Users\\alice\\bot", "agent"), ("\u00fcn\u00ef", "agent"), ("a" * 40, "agent"), ("a" * 32, "agent=" + "a" * 32),
    ("1bot", "agent"), ("bot;rm -rf", "agent"), ("", "agent"), ("claude-code_2-1_agent", "agent"),
])
def test_an_agent_name_from_the_environment_is_sanitised_or_dropped(value, who):
    assert aigate.agent_name("$AI_AGENT", {"AI_AGENT": value}) == who
    assert aigate.parse_trailer(aigate.trailer_line("pass", who, ["a" * 32])) is not None


def test_agent_names_come_from_a_fixed_map_and_the_commit_message():
    name = aigate.agent_name
    assert name("$CLAUDECODE", {"CLAUDECODE": "1"}) == "agent=claude-code"
    assert name("$GEMINI_CLI", {"GEMINI_CLI": "1"}) == "agent=gemini-cli"
    assert name("$AIGATE_AGENT", {"AIGATE_AGENT": "my-tool"}) == "agent=my-tool"
    assert name("$GIT_AUTHOR_NAME contains (aider)", {}) == "agent=aider"
    assert name("commit author contains (aider)", {}) == "agent=aider"
    assert name("AI trailer in a commit message", {}, "x\n\nCo-Authored-By: Copilot <c@x.io>") == "agent=copilot"
    assert name("AI trailer in a commit message", {}, "x\n\n" + CLAUDE) == "agent=claude"
    assert name("AIGATE_PROVENANCE", {"AIGATE_PROVENANCE": "agent"}) == "agent"
    assert name("$MY_OWN_BOT", {"MY_OWN_BOT": "1"}) == "agent"                  # a name from the repository's own config


# ---- stamping a message --------------------------------------------------------------------------------------------------

STAMP = "Aigate-Lite: 0.9.0 pass human sha256:" + "a" * 32


def parse_trailers(data: bytes) -> list:
    """What `git interpret-trailers --parse` lists for a message (comment tails removed first, as git's cleanup does)."""
    proc = subprocess.run(["git", "interpret-trailers", "--parse"], input=data, capture_output=True, check=True)
    return proc.stdout.decode("utf-8", "replace").splitlines()


@pytest.mark.parametrize("name, before, after", [
    ("subject only", b"fix: a\n", b"fix: a\n\n" + STAMP.encode() + b"\n"),
    ("no final newline", b"fix: a", b"fix: a\n\n" + STAMP.encode() + b"\n"),
    ("subject and body", b"fix: a\n\nbody line\n", b"fix: a\n\nbody line\n\n" + STAMP.encode() + b"\n"),
    ("trailer block", b"fix: a\n\nbody\n\nSigned-off-by: A <a@b.c>\n",
     b"fix: a\n\nbody\n\nSigned-off-by: A <a@b.c>\n" + STAMP.encode() + b"\n"),
    ("gerrit change id", b"fix: a\n\nChange-Id: I0123456789\n", b"fix: a\n\nChange-Id: I0123456789\n" + STAMP.encode() + b"\n"),
    ("cherry picked", b"fix: a\n\nbody\n\n(cherry picked from commit 0123abcd)\n",
     b"fix: a\n\nbody\n\n(cherry picked from commit 0123abcd)\n" + STAMP.encode() + b"\n"),
    ("prose last paragraph", b"fix: a\n\nSee: the doc\nand then more words\n",
     b"fix: a\n\nSee: the doc\nand then more words\n\n" + STAMP.encode() + b"\n"),
    ("trailing blank lines", b"fix: a\n\n\n\n", b"fix: a\n\n" + STAMP.encode() + b"\n"),
    ("non utf-8 body", b"fix: caf\xe9\n\nna\xefve\n", b"fix: caf\xe9\n\nna\xefve\n\n" + STAMP.encode() + b"\n"),
    ("earlier lines removed", b"fix: a\n\nAigate-Lite: 0.1.0 pass human sha256:" + b"1" * 32 + b"\n  continued\n"
     b"aigate-lite: 0.2.0 warn agent sha256:" + b"2" * 32 + b"\nSigned-off-by: A <a@b.c>\n",
     b"fix: a\n\nSigned-off-by: A <a@b.c>\n" + STAMP.encode() + b"\n"),
    ("amend keeps one", b"fix: a\n\n" + STAMP.replace("a" * 32, "b" * 32).encode() + b"\n",
     b"fix: a\n\n" + STAMP.encode() + b"\n"),
])
def test_stamp_message_places_one_line_in_the_trailer_block(name, before, after):
    got = aigate.stamp_message(before, STAMP)
    assert got == after, (name, got)
    assert got.lower().count(b"aigate-lite") == 1
    assert STAMP in parse_trailers(got.replace(b"\r\n", b"\n")), name


@pytest.mark.parametrize("name, before, tail", [
    ("editor comments", b"fix: a\n\n# Please enter the commit message\n# lines starting with '#' are ignored\n", None),
    ("scissors", b"fix: a\n\n# ------------------------ >8 ------------------------\n# Do not modify or remove the line above.\n"
                 b"diff --git a/x b/x\n+Aigate-Lite: from the diff\n", None),
    ("blank then comments", b"fix: a\n\nbody\n\n\n# comment\n#\n", None),
])
def test_stamp_message_keeps_the_comment_and_scissors_tail_untouched(name, before, tail):
    got = aigate.stamp_message(before, STAMP)
    cut = before.index(b"# ")
    assert got.endswith(before[cut:]) and got.count(STAMP.encode()) == 1, (name, got)
    assert got.index(STAMP.encode()) < got.index(before[cut:]), name
    if b"+Aigate-Lite: from the diff" in before:
        assert b"+Aigate-Lite: from the diff" in got                  # the diff after the scissors is never edited


def test_stamp_message_uses_the_comment_character_it_is_given():
    before = b"fix: a\n\n; a comment\n; another\n"
    got = aigate.stamp_message(before, STAMP, comment=";")
    assert got == b"fix: a\n\n" + STAMP.encode() + b"\n\n; a comment\n; another\n" or \
        got == b"fix: a\n\n" + STAMP.encode() + b"\n; a comment\n; another\n", got


def test_stamp_message_keeps_crlf_line_endings():
    got = aigate.stamp_message(b"fix: a\r\n\r\nbody\r\n", STAMP)
    assert got == b"fix: a\r\n\r\nbody\r\n\r\n" + STAMP.encode() + b"\r\n"
    assert got.count(b"\n") == got.count(b"\r\n")


@pytest.mark.parametrize("before", [b"", b"\n\n", b"# only a comment\n", b"   \n\t\n"])
def test_an_empty_message_is_never_stamped(before):
    assert aigate.stamp_message(before, STAMP) is None


# ---- the marker: written by a passing staged check, bound to HEAD and the index tree --------------------------------------

def test_the_index_key_changes_with_any_staged_entry_and_not_with_anything_else():
    row = ("M", "100644", "a.py", "a.py", "1" * 40, "2" * 40)
    other = ("M", "100644", "b.py", "b.py", "1" * 40, "2" * 40)
    assert aigate.index_key([row]) == aigate.index_key([row]) and aigate.index_key([row]) != aigate.index_key([row, other])
    assert aigate.index_key([row]) != aigate.index_key([(*row[:5], "3" * 40)])             # another blob
    assert aigate.index_key([row]) != aigate.index_key([("M", "100755", *row[2:])])         # another mode
    assert aigate.index_key([]) != aigate.index_key([row])                                  # an empty commit has a key too
    added = ("A", "100644", "a.py", "a.py", "0" * 40, "2" * 40)                              # the raw zero id and "no blob" are one
    assert aigate.index_key([added]) == aigate.index_key([("A", "100644", "a.py", "a.py", None, "2" * 40)])


def test_the_marker_text_is_the_json_of_the_marker():
    doc = {"v": 1, "version": "0.9.0", "head": "ab" * 20, "tree": "cd" * 32, "verdict": "warn", "who": "agent", "agent": "claude-code",
           "cfg": "none", "time": 1765800000}
    assert json.loads(aigate.marker_text(doc)) == doc and json.loads(aigate.marker_text({**doc, "agent": None}))["agent"] is None


def test_a_passing_staged_check_writes_the_marker_and_names_what_it_is_bound_to(repo):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    doc = json.loads(marker(repo).read_text(encoding="utf-8"))
    assert set(doc) == {"v", "version", "head", "tree", "verdict", "who", "agent", "cfg", "time"}
    assert doc["v"] == 1 and doc["version"] == aigate.__version__ and doc["verdict"] == "pass" and doc["who"] == "human"
    assert doc["head"] == repo.git("rev-parse", "HEAD").stdout.strip() and doc["tree"] == index_binding(repo)
    assert doc["agent"] is None and doc["cfg"] == "none" and isinstance(doc["time"], int)
    assert marker(repo).stat().st_size <= 4096


def test_the_marker_records_a_warn_verdict_and_the_config_blob_used(repo):
    stage(repo, {".aigate/lite.toml": 'version = 1\n', "a.py": TODO})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    doc = json.loads(marker(repo).read_text(encoding="utf-8"))
    assert doc["verdict"] == "warn"
    assert doc["cfg"] == repo.git("hash-object", ".aigate/lite.toml").stdout.strip() == repo.git("rev-parse", ":.aigate/lite.toml").stdout.strip()


def test_an_agent_check_binds_the_marker_to_the_config_at_head_and_names_the_agent(repo):
    repo.write(".aigate/lite.toml", "version = 1\n")
    repo.commit("config")
    repo.write(".aigate/lite.toml", "version = 1\n\n[limits]\nfunction_lines = 90\n")        # a worktree edit the agent cannot use
    repo.write("a.py", CLEAN)
    repo.git("add", "a.py")
    assert repo.run("check", "--staged", env=env(repo, CLAUDECODE="1")).returncode == 0
    doc = json.loads(marker(repo).read_text(encoding="utf-8"))
    assert doc["who"] == "agent" and doc["agent"] == "claude-code" and doc["cfg"] == config_blob(repo, "HEAD")


@pytest.mark.parametrize("how", ["fix", "skip", "trailer off"])
def test_a_check_that_does_not_pass_leaves_no_marker_and_removes_the_old_one(repo, how):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0 and marker(repo).exists()
    extra = {}
    if how == "fix":
        stage(repo, {"bad.py": EVAL})
    elif how == "skip":
        extra["AIGATE_SKIP"] = "1"
    else:
        stage(repo, {".aigate/lite.toml": "version = 1\n\n[gate]\ntrailer = false\n"})
    proc = repo.run("check", "--staged", env=env(repo, **extra))
    assert proc.returncode == (1 if how == "fix" else 0), proc.stdout
    assert not marker(repo).exists(), how


def test_nothing_staged_still_writes_the_marker_so_an_empty_commit_gets_a_trailer(repo):
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    assert marker(repo).exists()


def test_a_check_with_an_explicit_config_file_writes_no_marker(repo):
    stage(repo, {"a.py": CLEAN})
    repo.write("other.toml", "version = 1\n")
    assert repo.run("check", "--staged", "--config", "other.toml", env=env(repo)).returncode == 0
    assert not marker(repo).exists()


def test_a_range_or_all_check_never_writes_a_marker(repo):
    assert repo.run("check", "--range", "HEAD~0..HEAD", env=env(repo)).returncode == 0
    assert repo.run("check", "--all", "--offline", env=env(repo)).returncode == 0
    assert not marker(repo).exists()


# ---- commit-msg by hand: stale, consumed, forged ----------------------------------------------------------------------------

def msgfile(tmp_path, text=b"add a\n"):
    path = tmp_path / "MSG"
    path.write_bytes(text)
    return path


def test_the_commit_msg_command_stamps_once_and_consumes_the_marker(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    path = msgfile(tmp_path)
    proc = check_commit_msg(repo, path)
    assert proc.returncode == 0 and proc.stdout == "" and proc.stderr == "", proc.stderr
    assert len(lines_of(path.read_text())) == 1 and not marker(repo).exists()
    again = msgfile(tmp_path, b"second\n")
    assert check_commit_msg(repo, again).returncode == 0 and again.read_bytes() == b"second\n"      # consumed: silent no-op


def test_no_marker_means_the_message_is_left_alone_and_nothing_is_printed(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    path = msgfile(tmp_path)
    proc = check_commit_msg(repo, path)
    assert proc.returncode == 0 and proc.stdout == "" and proc.stderr == "" and path.read_bytes() == b"add a\n"


def test_a_marker_for_another_index_tree_is_stale_and_gets_no_trailer(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    stage(repo, {"b.py": CLEAN})                                            # the index changed after the check
    path = msgfile(tmp_path)
    proc = check_commit_msg(repo, path)
    assert proc.returncode == 0 and path.read_bytes() == b"add a\n" and not marker(repo).exists()
    assert "no trailer added: the staged files changed after the check" in proc.stderr
    assert len(proc.stderr.strip().splitlines()) == 1 and proc.stdout == ""


def test_a_marker_for_another_head_is_stale(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    repo.git("commit", "-q", "--no-verify", "-m", "moved on")                # HEAD moved; the index now equals HEAD
    path = msgfile(tmp_path)
    proc = check_commit_msg(repo, path)
    assert path.read_bytes() == b"add a\n" and "no trailer added" in proc.stderr


def test_a_marker_from_another_tool_version_or_age_or_shape_is_stale(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    for fields in ({"version": "0.0.1"}, {"v": 2}, {"time": 1}, {"time": "x"}, {"verdict": "fix"}):
        write_marker(repo, **fields)
        path = msgfile(tmp_path)
        assert check_commit_msg(repo, path).returncode == 0 and path.read_bytes() == b"add a\n", fields
        assert not marker(repo).exists()
    marker(repo).parent.mkdir(parents=True, exist_ok=True)
    marker(repo).write_text("not json", encoding="utf-8")
    path = msgfile(tmp_path)
    assert check_commit_msg(repo, path).returncode == 0 and path.read_bytes() == b"add a\n" and not marker(repo).exists()


def test_a_marker_in_another_worktree_is_never_read(repo, tmp_path):
    other = tmp_path / "linked"
    repo.git("worktree", "add", "-q", str(other), "-b", "side")
    twin = GitRepo.__new__(GitRepo)
    twin.path, twin.env = other, repo.env
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0 and marker(repo).exists()
    stage(twin, {"a.py": CLEAN})                                            # the same content, the same HEAD, another worktree
    path = msgfile(tmp_path)
    assert twin.run("check", "--commit-msg", str(path), env=env(twin)).returncode == 0
    assert path.read_bytes() == b"add a\n" and marker(repo).exists()
    assert twin.run("check", "--staged", env=env(twin)).returncode == 0
    wt_dir = twin.git("rev-parse", "--absolute-git-dir").stdout.strip()
    assert os.path.isfile(os.path.join(wt_dir, "aigate", "trailer.json")) and "worktrees" in wt_dir.replace("\\", "/")


def test_a_commit_in_a_linked_worktree_gets_its_trailer(hooked, tmp_path):
    other = tmp_path / "linked"
    hooked.git("worktree", "add", "-q", str(other), "-b", "side")
    twin = GitRepo.__new__(GitRepo)
    twin.path, twin.env = other, hooked.env
    proc = commit(twin, "add a in the worktree", files={"a.py": CLEAN})
    assert proc.returncode == 0, proc.stderr
    assert the_trailer(twin)["hashes"][0] == expected_hash(twin)
    assert not (git_dir(hooked) / "aigate" / "trailer.json").exists()


def test_an_aborted_editor_leaves_a_marker_that_the_next_commit_replaces(hooked, tmp_path):
    stage(hooked, {"a.py": CLEAN})
    aborted = hooked.git("commit", "-q", env=env(hooked, GIT_EDITOR="false"), check=False)
    assert aborted.returncode != 0 and marker(hooked).exists()
    proc = commit(hooked, "add a")
    assert proc.returncode == 0 and len(lines_of(message(hooked))) == 1 and not marker(hooked).exists()


# ---- the hook flow ---------------------------------------------------------------------------------------------------------

def test_a_normal_commit_carries_exactly_one_matching_trailer(hooked):
    proc = commit(hooked, "add a", files={"a.py": CLEAN})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    got = the_trailer(hooked)
    assert got["version"] == aigate.__version__ and got["verdict"] == "pass" and got["who"] == "human"
    assert got["hashes"][0] == expected_hash(hooked)
    assert message(hooked).startswith("add a\n\nAigate-Lite: ")
    assert not marker(hooked).exists()
    valid_in_ci(hooked)


def test_a_person_with_a_warning_gets_a_warn_trailer(hooked):
    proc = commit(hooked, "add a todo", files={"a.py": TODO})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert the_trailer(hooked)["verdict"] == "warn"


def test_a_stopped_commit_leaves_no_commit_and_no_marker(hooked):
    before = hooked.git("rev-parse", "HEAD").stdout
    proc = commit(hooked, "add eval", files={"bad.py": EVAL})
    assert proc.returncode != 0 and hooked.git("rev-parse", "HEAD").stdout == before and not marker(hooked).exists()
    again = commit(hooked, "add a", files={"bad.py": CLEAN})
    assert again.returncode == 0 and len(lines_of(message(hooked))) == 1


def test_no_verify_adds_no_trailer(hooked):
    assert commit(hooked, "quick", "--no-verify", files={"a.py": CLEAN}).returncode == 0
    assert lines_of(message(hooked)) == []


def test_aigate_skip_adds_no_trailer(hooked):
    assert commit(hooked, "skipped", files={"a.py": CLEAN}, AIGATE_SKIP="1").returncode == 0
    assert lines_of(message(hooked)) == [] and not marker(hooked).exists()


def test_a_message_with_forged_lines_ends_with_exactly_one_real_line(hooked):
    forged = "x\n\nAigate-Lite: 0.0.0 pass human sha256:" + "0" * 32 + "\naigate-lite: 0.1.0 warn agent sha256:" + "f" * 32 + "\n  more\nSigned-off-by: A <a@b.c>"
    assert commit(hooked, forged, files={"a.py": CLEAN}).returncode == 0
    assert len(lines_of(message(hooked))) == 1 and the_trailer(hooked)["hashes"][0] == expected_hash(hooked)
    assert "Signed-off-by: A <a@b.c>\nAigate-Lite: " in message(hooked)


def test_the_trailer_is_off_with_trailer_false(repo):
    stage(repo, {".aigate/lite.toml": "version = 1\n\n[gate]\ntrailer = false\n"})
    repo.git("commit", "-q", "--no-verify", "-m", "config")
    out = install(repo).stdout
    assert "commit-msg hook not installed ([gate] trailer = false)" in out
    assert not (git_dir(repo) / "hooks" / "commit-msg").exists()
    assert commit(repo, "add a", files={"a.py": CLEAN}).returncode == 0
    assert lines_of(message(repo)) == [] and not marker(repo).exists()


def test_trailer_false_in_the_config_turns_off_stamping_even_with_the_hook_installed(hooked):
    hooked.write(".aigate/lite.toml", "version = 1\n\n[gate]\ntrailer = false\n")
    assert commit(hooked, "config and a", files={"a.py": CLEAN}).returncode == 0
    assert lines_of(message(hooked)) == [] and not marker(hooked).exists()


def test_an_agent_cannot_turn_the_trailer_off_for_its_own_change(hooked):
    hooked.write(".aigate/lite.toml", "version = 1\n\n[gate]\ntrailer = false\n")        # a worktree edit; HEAD's config rules an agent
    hooked.write("a.py", CLEAN)
    hooked.git("add", "a.py")
    assert hooked.run("check", "--staged", env=env(hooked, CLAUDECODE="1")).returncode == 0
    assert marker(hooked).exists()


def test_an_agents_commit_says_agent_and_its_name(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}, CLAUDECODE="1").returncode == 0
    got = the_trailer(hooked)
    assert got["who"] == "agent=claude-code" and got["hashes"][0] == expected_hash(hooked)


def test_a_hostile_agent_name_never_reaches_the_trailer(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}, AI_AGENT="/home/alice/my agent").returncode == 0
    text = message(hooked)
    assert the_trailer(hooked)["who"] == "agent" and "alice" not in text and "/" not in lines_of(text)[0]


# ---- a message that names an AI (the commit-msg hook is the first place it is visible) -----------------------------------

def test_a_clean_change_with_an_ai_coauthor_line_is_stamped_as_an_agents(hooked):
    assert commit(hooked, f"add a\n\n{CLAUDE}", files={"a.py": CLEAN}).returncode == 0
    got = the_trailer(hooked)
    assert got["who"] == "agent=claude" and got["verdict"] == "pass" and got["hashes"][0] == expected_hash(hooked)
    assert f"{CLAUDE}\nAigate-Lite: " in message(hooked)


def test_a_change_only_an_agent_may_not_make_is_stopped_when_the_message_names_an_ai(hooked):
    before = hooked.git("rev-parse", "HEAD").stdout
    proc = commit(hooked, f"add a workflow\n\n{CLAUDE}", files=WORKFLOW)
    assert proc.returncode != 0 and hooked.git("rev-parse", "HEAD").stdout == before
    assert "names an AI agent" in proc.stderr and "scope.forbidden_path" in proc.stdout + proc.stderr
    assert not marker(hooked).exists()
    person = commit(hooked, "add a workflow", files=WORKFLOW)
    assert person.returncode == 0 and the_trailer(hooked)["who"] == "human"      # the same change without the AI line


def test_a_forged_human_marker_under_an_agent_is_judged_as_an_agent(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    write_marker(repo, who="human")
    path = msgfile(tmp_path)
    proc = check_commit_msg(repo, path, CLAUDECODE="1")
    assert proc.returncode == 0, proc.stderr
    assert parse(lines_of(path.read_text())[0])["who"] == "agent=claude-code"
    stage(repo, WORKFLOW)
    write_marker(repo, who="human")
    path = msgfile(tmp_path)
    proc = check_commit_msg(repo, path, CLAUDECODE="1")
    assert proc.returncode == 1 and path.read_bytes() == b"add a\n" and "scope.forbidden_path" in proc.stdout + proc.stderr


def test_the_message_of_a_person_with_no_ai_signal_is_not_rejudged(repo, tmp_path):
    stage(repo, WORKFLOW)
    write_marker(repo, who="human")
    path = msgfile(tmp_path)
    assert check_commit_msg(repo, path).returncode == 0
    assert parse(lines_of(path.read_text())[0])["who"] == "human"


def test_the_ai_author_name_of_aider_makes_the_commit_an_agents(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}, GIT_AUTHOR_NAME="Dev (aider)").returncode == 0
    assert the_trailer(hooked)["who"] == "agent=aider"


# ---- chaining a foreign commit-msg hook (commitlint, a Change-Id hook) -------------------------------------------------------

FOREIGN = "#!/bin/sh\necho foreign-ran\nprintf '\\nChange-Id: I0123456789abcdef\\n' >> \"$1\"\n"


def foreign_hook(repo, text=FOREIGN):
    path = git_dir(repo) / "hooks" / "commit-msg"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o755)
    return path


def test_a_foreign_commit_msg_hook_is_refused_then_kept_and_run_first(repo):
    foreign = foreign_hook(repo)
    proc = repo.run("install", env=env(repo))
    assert proc.returncode == 1 and "first line: echo foreign-ran" in proc.stdout and "--force" in proc.stdout
    assert foreign.read_text() == FOREIGN and not (git_dir(repo) / "hooks" / "pre-commit").exists()      # nothing half installed
    assert repo.run("install", "--force", env=env(repo)).returncode == 0
    assert (git_dir(repo) / "hooks" / "commit-msg.local").read_text() == FOREIGN
    proc = commit(repo, "add a", files={"a.py": CLEAN})
    assert proc.returncode == 0 and "foreign-ran" in proc.stdout + proc.stderr
    text = message(repo)
    assert "Change-Id: I0123456789abcdef\nAigate-Lite: " in text and len(lines_of(text)) == 1
    assert repo.run("uninstall", env=env(repo)).returncode == 0
    assert (git_dir(repo) / "hooks" / "commit-msg").read_text() == FOREIGN and not (git_dir(repo) / "hooks" / "commit-msg.local").exists()
    assert not (git_dir(repo) / "hooks" / "pre-commit").exists()


def test_a_foreign_commit_msg_hook_that_rejects_stops_the_commit_before_any_trailer(repo):
    foreign_hook(repo, "#!/bin/sh\necho 'subject too long' >&2\nexit 1\n")
    assert repo.run("install", "--force", env=env(repo)).returncode == 0
    before = repo.git("rev-parse", "HEAD").stdout
    proc = commit(repo, "add a", files={"a.py": CLEAN})
    assert proc.returncode != 0 and "subject too long" in proc.stderr and repo.git("rev-parse", "HEAD").stdout == before


@pytest.mark.parametrize("text, tool", [
    ("#!/bin/sh\nnpx --no -- commitlint --edit \"$1\"\n", "commitlint"),
    ("#!/bin/sh\n# From Gerrit Code Review 3.9.0\nCHANGE_ID_AFTER=\"Bug|Issue\"\n", "gerrit"),
    ("#!/bin/sh\n. \"$(dirname \"$0\")/_/husky.sh\"\nnpx commitlint\n", "husky"),
])
def test_describe_hook_knows_commitlint_and_gerrit(text, tool):
    assert tool in aigate.describe_hook(text)[1].lower()


# ---- the three hook modes ----------------------------------------------------------------------------------------------------

def wrapper(tmp_path, log):
    exe = tmp_path / "bin dir" / "gate"
    exe.parent.mkdir()
    py, script = sys.executable.replace("\\", "/"), str(aigate.__file__).replace("\\", "/")
    exe.write_bytes((f"#!/bin/sh\necho \"$*\" >> '{log.as_posix()}'\nexec '{py}' '{script}' \"$@\"\n").encode())
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return str(exe).replace("\\", "/")


@pytest.mark.parametrize("mode", ["path", "vendored", "installed"])
def test_the_commit_gets_its_trailer_in_every_hook_mode(repo, tmp_path, mode):
    log = tmp_path / "calls.log"
    extra = {}
    if mode == "installed":
        install(repo, "--mode", "installed")
        extra["AIGATE_BIN"] = wrapper(tmp_path, log)
    else:
        install(repo, *(["--vendor"] if mode == "vendored" else []))
    assert (git_dir(repo) / "hooks" / "commit-msg").exists()
    proc = commit(repo, "add a", files={"a.py": CLEAN}, **extra)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert the_trailer(repo)["hashes"][0] == expected_hash(repo)
    if mode == "installed":
        calls = log.read_text().splitlines()
        assert "check --staged" in calls and any(c.startswith("check --commit-msg ") and c.endswith("COMMIT_EDITMSG") for c in calls), calls


@needs_sh
def test_with_no_marker_the_commit_msg_hook_starts_no_interpreter(repo, tmp_path):
    log = tmp_path / "calls.log"
    install(repo, "--mode", "installed")
    exe = wrapper(tmp_path, log)
    commit(repo, "quick", "--no-verify", files={"a.py": CLEAN}, AIGATE_BIN=exe)          # --no-verify skips both hooks
    stage(repo, {"b.py": CLEAN})
    hook = git_dir(repo) / "hooks" / "commit-msg"
    path = msgfile(tmp_path)
    proc = subprocess.run([SH, str(hook), str(path)], cwd=repo.path, env=env(repo, AIGATE_BIN=exe), capture_output=True, text=True)
    assert proc.returncode == 0 and not log.exists() and path.read_bytes() == b"add a\n"


def test_the_commit_msg_hook_text_chains_first_and_uses_the_message_file(repo):
    install(repo)
    text = (git_dir(repo) / "hooks" / "commit-msg").read_text()
    assert aigate.HOOK_MARK in text and '"$HOOK_DIR/commit-msg.local" "$@"' in text
    assert 'check --commit-msg "$1"' in text and "trailer.json" in text
    assert aigate.hook_script("commit-msg", True, "py", "x").count("check --commit-msg") == 1
    installed = aigate.hook_script("commit-msg", False, "py", "x", mode="installed")
    assert 'MSG="$1"' in installed and 'check --commit-msg "$MSG"' in installed


# ---- the message file as git hands it over ---------------------------------------------------------------------------------

def test_a_crlf_message_file_keeps_its_line_endings(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    path = msgfile(tmp_path, b"add a\r\n\r\nbody\r\n")
    assert check_commit_msg(repo, path).returncode == 0
    data = path.read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") and data.startswith(b"add a\r\n\r\nbody\r\n\r\nAigate-Lite: ")


def test_a_message_with_a_non_utf8_body_is_stamped_byte_for_byte(hooked, tmp_path):
    stage(hooked, {"a.py": CLEAN})
    path = tmp_path / "latin1.txt"
    path.write_bytes("caf\u00e9 au lait\n".encode("latin-1"))
    proc = hooked.git("-c", "i18n.commitEncoding=iso-8859-1", "commit", "-q", "-F", str(path), env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    raw = subprocess.run(["git", "cat-file", "commit", "HEAD"], cwd=hooked.path, capture_output=True).stdout
    assert "caf\u00e9 au lait".encode("latin-1") in raw and raw.count(b"Aigate-Lite: ") == 1


def test_a_message_over_a_megabyte_is_left_alone_with_one_line(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    path = msgfile(tmp_path, b"x" * (1_100_000) + b"\n")
    proc = check_commit_msg(repo, path)
    assert proc.returncode == 0 and path.stat().st_size == 1_100_001 and len(proc.stderr.strip().splitlines()) == 1


def test_the_editor_scissors_and_template_flow_inserts_above_the_comments(hooked, tmp_path):
    editor = tmp_path / "editor.sh"
    editor.write_text("#!/bin/sh\n{ echo 'edited subject'; cat \"$1\"; } > \"$1.new\" && mv \"$1.new\" \"$1\"\n", encoding="utf-8", newline="\n")
    editor.chmod(0o755)
    template = tmp_path / "template.txt"
    template.write_text("\n# describe the change\n", encoding="utf-8", newline="\n")
    stage(hooked, {"a.py": CLEAN})
    for flags in (["-v"], ["-v", "--cleanup=scissors"], ["--cleanup=strip"], ["-t", str(template)]):
        stage(hooked, {"a.py": CLEAN + "# " + " ".join(flags) + "\n"})
        proc = hooked.git("commit", "-q", *flags, env=env(hooked, GIT_EDITOR='"' + str(editor).replace("\\", "/") + '"'), check=False)
        assert proc.returncode == 0, (flags, proc.stdout, proc.stderr)
        text = message(hooked)
        assert text.startswith("edited subject\n\nAigate-Lite: ") and len(lines_of(text)) == 1, (flags, text)
        trailers = subprocess.run(["git", "interpret-trailers", "--parse"], input=text.encode(), capture_output=True).stdout.decode()
        assert trailers.startswith("Aigate-Lite: "), (flags, trailers)


@pytest.mark.parametrize("cleanup", ["default", "strip", "whitespace", "verbatim", "scissors"])
def test_every_cleanup_mode_keeps_exactly_one_trailer(hooked, tmp_path, cleanup):
    path = tmp_path / "m.txt"
    path.write_text("subject\n\nbody\n", encoding="utf-8", newline="\n")
    stage(hooked, {"a.py": CLEAN})
    flags = [] if cleanup == "default" else [f"--cleanup={cleanup}"]
    proc = hooked.git("commit", "-q", *flags, "-F", str(path), env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    assert len(lines_of(message(hooked))) == 1
    assert "Aigate-Lite: " in subprocess.run(["git", "interpret-trailers", "--parse"], input=message(hooked).encode(),
                                                capture_output=True).stdout.decode()


# ---- amend -------------------------------------------------------------------------------------------------------------------

def test_an_amend_replaces_the_line_and_carries_two_hashes(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    first = the_trailer(hooked)
    old_head = hooked.git("rev-parse", "HEAD").stdout.strip()
    vs_old = ref_trailer_hash("none", ref_change_id(hooked, old_head))                # the index equals HEAD: an empty change
    proc = hooked.git("commit", "-q", "--amend", "--no-edit", env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    got = the_trailer(hooked)
    assert len(got["hashes"]) == 2 and got["hashes"] == [vs_old, expected_hash(hooked)] and got["hashes"][1] == first["hashes"][0]
    valid_in_ci(hooked)


def test_an_amend_with_new_changes_is_valid_against_the_original_parent(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    stage(hooked, {"b.py": CLEAN})
    proc = hooked.git("commit", "-q", "--amend", "--no-edit", env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    assert len(lines_of(message(hooked))) == 1 and expected_hash(hooked) in the_trailer(hooked)["hashes"]
    valid_in_ci(hooked)


def test_a_reset_author_amend_is_not_recognised_and_carries_one_hash(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}, GIT_AUTHOR_DATE="2020-01-01T00:00:00+0000").returncode == 0
    proc = hooked.git("commit", "-q", "--amend", "--no-edit", "--reset-author", env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    assert len(the_trailer(hooked)["hashes"]) == 1 and expected_hash(hooked) not in the_trailer(hooked)["hashes"]


# ---- the table of git operations -----------------------------------------------------------------------------------------------

def test_commit_a_and_commit_paths_use_the_index_git_will_commit(hooked):
    assert commit(hooked, "base", files={"a.py": CLEAN, "b.py": CLEAN}).returncode == 0
    hooked.write("a.py", CLEAN + "\n\ndef more():\n    return 2\n")                    # an unstaged edit: `commit -a` stages it
    assert hooked.git("commit", "-q", "-a", "-m", "all", env=env(hooked), check=False).returncode == 0
    assert the_trailer(hooked)["hashes"][0] == expected_hash(hooked)
    hooked.write("a.py", CLEAN + "\n\ndef three():\n    return 3\n")
    hooked.write("b.py", CLEAN + "\n\ndef four():\n    return 4\n")
    hooked.git("add", "b.py")                                                         # staged, but not named below
    proc = hooked.git("commit", "-q", "-m", "only a", "a.py", env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    assert the_trailer(hooked)["hashes"][0] == expected_hash(hooked)
    assert hooked.git("diff", "--cached", "--name-only").stdout.split() == ["b.py"]


def test_an_empty_commit_gets_a_trailer_for_the_empty_change(hooked):
    proc = hooked.git("commit", "-q", "--allow-empty", "-m", "empty", env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    assert the_trailer(hooked)["hashes"][0] == expected_hash(hooked)
    assert expected_hash(hooked) == ref_trailer_hash("none", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")


def test_a_cherry_pick_carries_the_trailer_and_a_revert_has_none(hooked):
    """What git does today: cherry-pick and revert run neither commit hook, so a trailer is carried or absent."""
    topic(hooked)
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    sha = hooked.git("rev-parse", "HEAD").stdout.strip()
    hooked.git("checkout", "-q", "main")
    assert hooked.git("cherry-pick", "-x", sha, env=env(hooked), check=False).returncode == 0
    text = message(hooked)
    assert len(lines_of(text)) == 1 and "(cherry picked from commit" in text
    hooked.git("revert", "--no-edit", "HEAD", env=env(hooked))
    assert lines_of(message(hooked)) == [] and not marker(hooked).exists()


def test_merge_squash_then_commit_is_stamped_once(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    hooked.git("checkout", "-q", "-b", "feat")
    assert commit(hooked, "feat one", files={"f1.py": CLEAN}).returncode == 0
    assert commit(hooked, "feat two", files={"f2.py": CLEAN}).returncode == 0
    hooked.git("checkout", "-q", "main")
    hooked.git("merge", "--squash", "feat")
    proc = hooked.git("commit", "-q", "-F", str(git_dir(hooked) / "SQUASH_MSG"), env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    text = message(hooked)
    assert len([ln for ln in text.splitlines() if ln.startswith("Aigate-Lite:")]) == 1        # the quoted log is indented
    assert "    Aigate-Lite: " in text


# ---- the change id is the same at commit-msg time (index) and later (the commit), for awkward changes -------------------------

def _binary(repo):
    (repo.path / "blob.bin").write_bytes(b"\x00\x01\xff\xfe" * 300 + b"\r\n\x00")


def _mode(repo):
    repo.write("run.sh", "#!/bin/sh\necho hi\n")
    repo.commit("script")


def _mode_change(repo):
    (repo.path / "run.sh").chmod(0o755)                     # on POSIX `add -A` reads the mode from the disk
    repo.git("update-index", "--chmod=+x", "run.sh")         # with core.filemode=false (Windows) only the index has it


def _symlink(repo):
    blob = repo.git("hash-object", "-w", "--stdin", input="target.txt").stdout.strip()
    repo.git("update-index", "--add", "--cacheinfo", f"120000,{blob},link")


def _gitlink(repo):
    repo.git("update-index", "--add", "--cacheinfo", f"160000,{'ab' * 20},vendor/sub")


def _delete_base(repo):
    repo.write("old.py", CLEAN)
    repo.commit("old")


def _delete(repo):
    repo.git("rm", "-q", "old.py")


def _empty(repo):
    (repo.path / "empty.txt").write_bytes(b"")


def _no_eol(repo):
    (repo.path / "noeol.txt").write_bytes(b"no newline at the end")


def _odd_path(repo):
    repo.write("dir with space/\u00fcn\u00ef c\u00f6d\u00e9.py", CLEAN)
    repo.write("quote'd.py", CLEAN)


def _crlf(repo):
    repo.git("config", "core.autocrlf", "true")
    (repo.path / "win.txt").write_bytes(b"one\r\ntwo\r\n")


def _rewrite(repo):
    repo.write("a.py", "def a():\n    return 1\n")
    repo.commit("a one")


def _rewrite_edit(repo):
    repo.write("a.py", "def a():\n    return 2\n\n\ndef b():\n    return 3\n")


@pytest.mark.parametrize("name, prepare, change", [
    ("binary", None, _binary), ("mode change", _mode, _mode_change), ("symlink", None, _symlink), ("gitlink", None, _gitlink),
    ("deletion", _delete_base, _delete), ("empty file", None, _empty), ("no EOL", None, _no_eol), ("odd paths", None, _odd_path),
    ("crlf with autocrlf", None, _crlf), ("edit", _rewrite, _rewrite_edit),
])
def test_the_hash_at_commit_msg_equals_the_hash_of_the_commit_in_ci(hooked, name, prepare, change):
    if prepare:
        prepare(hooked)
    topic(hooked)
    change(hooked)
    if name not in ("symlink", "gitlink"):                   # those two are put into the index directly: `add -A` would drop them
        hooked.git("add", "-A")
    proc = hooked.git("commit", "-q", "-m", name, env=env(hooked), check=False)
    assert proc.returncode == 0, (name, proc.stdout, proc.stderr)
    assert the_trailer(hooked)["hashes"][0] == expected_hash(hooked), name
    valid_in_ci(hooked)


@pytest.mark.parametrize("setting", ["diff.noprefix=true", "diff.mnemonicPrefix=true", "diff.algorithm=patience",
                                     "diff.renames=copies", "diff.context=9", "diff.submodule=log", "diff.indentHeuristic=true",
                                     "diff.interHunkContext=5", "core.quotePath=false"])
def test_the_hash_does_not_depend_on_the_users_diff_settings(hooked, setting):
    key, value = setting.split("=")
    hooked.git("config", key, value)
    hooked.write("lib.py", "".join(f"def f{i}():\n    return {i}\n\n\n" for i in range(12)))
    hooked.git("add", "-A")
    hooked.git("commit", "-q", "--no-verify", "-m", "lib")
    topic(hooked)
    hooked.write("lib.py", "".join(f"def f{i}():\n    return {i + (1 if i in (3, 4, 9) else 0)}\n\n\n" for i in range(12)))
    hooked.git("add", "-A")
    assert hooked.git("commit", "-q", "-m", "tune", env=env(hooked), check=False).returncode == 0
    assert the_trailer(hooked)["hashes"][0] == expected_hash(hooked)


def test_a_gitattributes_that_calls_a_file_binary_or_filtered_does_not_change_the_hash(hooked):
    hooked.write(".gitattributes", "*.dat -diff\n*.txt diff=weird\n")
    hooked.git("config", "diff.weird.textconv", "false")
    hooked.write("a.dat", "one\ntwo\n")
    hooked.write("b.txt", "x\n")
    hooked.git("add", "-A")
    assert hooked.git("commit", "-q", "-m", "attrs", env=env(hooked), check=False).returncode == 0
    assert the_trailer(hooked)["hashes"][0] == expected_hash(hooked)


# ---- hook text and one stderr line: a failing stamp never blocks a commit ------------------------------------------------------

def test_an_unreadable_message_file_is_one_stderr_line_and_exit_zero(repo, tmp_path):
    stage(repo, {"a.py": CLEAN})
    assert repo.run("check", "--staged", env=env(repo)).returncode == 0
    proc = check_commit_msg(repo, tmp_path / "does-not-exist")
    assert proc.returncode == 0 and proc.stdout == "" and len(proc.stderr.strip().splitlines()) == 1


def test_the_flag_is_hidden_and_exclusive_with_the_other_targets(repo, tmp_path):
    helptext = repo.run("check", "--help", env=env(repo)).stdout
    assert "commit-msg" not in helptext
    proc = repo.run("check", "--staged", "--commit-msg", str(tmp_path / "m"), env=env(repo))
    assert proc.returncode == 2 and "not allowed with" in proc.stderr


# ---- review fixes: a line is ours only with the full trailer shape, never on line 1 ------------------------------------------------

SHAPED = "Aigate-Lite: 0.1.0 pass human sha256:" + "1" * 32


@pytest.mark.parametrize("before", [
    b"aigate-lite: fix the parser\n",
    b"aigate-lite: fix the parser\n\nLonger body here.\n",
    b"fix: a\n\naigate-lite: a note in the body\n\nSigned-off-by: A <a@b.c>\n",
    b"fix: a\n\nAigate-Lite: bogus\nSigned-off-by: A <a@b.c>\n",
    ("Aigate-Lite: 0.1.0 pass human sha256:" + "1" * 32 + "\n\nbody\n").encode(),                      # line 1 is never touched
])
def test_a_line_that_is_not_a_full_trailer_below_the_subject_is_never_removed(before):
    got = aigate.stamp_message(before, STAMP)
    assert got is not None and got.startswith(before.rstrip(b"\n")), got
    assert got.count(STAMP.encode()) == 1 and got.lower().count(b"aigate-lite") == before.lower().count(b"aigate-lite") + 1


def test_a_full_trailer_line_outside_the_last_paragraph_is_not_ours_to_remove():
    before = ("fix: a\n\n" + SHAPED + "\n\nmore prose after it\n").encode()
    got = aigate.stamp_message(before, STAMP)
    assert SHAPED.encode() in got and got.count(STAMP.encode()) == 1


@pytest.mark.parametrize("subject, body", [
    ("aigate-lite: fix the parser", ["Longer body here."]),
    ("aigate-lite: bump vendored copy", []),
    ("Aigate-Lite: docs", ["Why: it was wrong."]),
])
def test_a_conventional_commit_subject_naming_the_tool_survives_and_is_stamped(hooked, subject, body):
    stage(hooked, {"a.py": CLEAN})
    flags = [x for b in body for x in ("-m", b)]
    assert hooked.git("commit", "-q", "-m", subject, *flags, env=env(hooked), check=False).returncode == 0
    assert hooked.git("log", "-1", "--format=%s").stdout.strip() == subject
    assert the_trailer(hooked)["hashes"][0] == expected_hash(hooked)
    valid_in_ci(hooked)


# ---- review fixes: an amend never launders a commit the hooks did not check ---------------------------------------------------------

@pytest.mark.parametrize("who", ["person", "agent"])
def test_an_amend_of_a_no_verify_commit_is_not_stamped_as_valid(hooked, who):
    extra = {"CLAUDECODE": "1"} if who == "agent" else {}
    topic(hooked)
    stage(hooked, {"a.py": BREAKPOINT})
    assert hooked.git("commit", "-q", "--no-verify", "-m", "quick", env=env(hooked), check=False).returncode == 0
    proc = hooked.git("commit", "-q", "--amend", "--no-edit", env=env(hooked, **extra), check=False)
    assert proc.returncode == 0, proc.stderr
    amended = lines_of(message(hooked))
    assert len(amended) <= 1 and (not amended or len(parse(amended[0])["hashes"]) == 1), amended         # no hash against HEAD^
    data = ci_json(hooked, **extra)
    found = trailer_findings(data)
    assert [f["rule"] for f in found] in (["gate.trailer_mismatch"], ["gate.bypassed"]), found
    assert found[0]["action"] == ("fix" if who == "agent" else "warn")


def test_an_amend_carries_the_second_hash_only_when_head_itself_was_validly_stamped(hooked):
    assert commit(hooked, "add a", files={"a.py": CLEAN}).returncode == 0
    forged_head = message(hooked).replace(the_trailer(hooked)["hashes"][0], "f" * 32)
    hooked.git("commit", "-q", "--amend", "--no-verify", "-m", forged_head, env=env(hooked))          # HEAD's trailer is wrong
    stage(hooked, {"b.py": CLEAN})
    assert hooked.git("commit", "-q", "--amend", "--no-edit", env=env(hooked), check=False).returncode == 0
    assert len(the_trailer(hooked)["hashes"]) == 1


# ---- review fixes: the marker test of the commit-msg hook runs no git --------------------------------------------------------------

@needs_sh
def test_the_commit_msg_hook_without_a_marker_starts_no_git_and_no_python(hooked, tmp_path):
    shim = tmp_path / "shim"
    shim.mkdir()
    log = tmp_path / "calls.log"
    (shim / "git").write_text(f"#!/bin/sh\necho \"$@\" >> '{log.as_posix()}'\nexit 1\n", encoding="utf-8", newline="\n")
    (shim / "git").chmod(0o755)
    msg = tmp_path / "msg"
    msg.write_text("fix: a\n", encoding="utf-8", newline="\n")
    hook = git_dir(hooked) / "hooks" / "commit-msg"
    path = str(shim) + os.pathsep + os.environ.get("PATH", "")
    proc = subprocess.run([SH, str(hook), str(msg)], cwd=hooked.path, env=env(hooked, PATH=path), capture_output=True, text=True)
    assert proc.returncode == 0 and proc.stderr == "" and msg.read_text() == "fix: a\n"
    assert not log.exists(), log.read_text()


@needs_sh
def test_the_commit_msg_hook_finds_the_marker_in_a_linked_worktree_and_a_separate_git_dir(hooked, tmp_path):
    other = tmp_path / "linked"
    hooked.git("worktree", "add", "-q", str(other), "-b", "side")
    twin = GitRepo.__new__(GitRepo)
    twin.path, twin.env = other, hooked.env
    stage(twin, {"a.py": CLEAN})
    assert twin.run("check", "--staged", env=env(twin)).returncode == 0
    msg = tmp_path / "msg"
    msg.write_text("fix: a\n", encoding="utf-8", newline="\n")
    proc = subprocess.run([SH, str(git_dir(hooked) / "hooks" / "commit-msg"), str(msg)], cwd=other, env=env(twin),
                          capture_output=True, text=True)
    assert proc.returncode == 0 and len(lines_of(msg.read_text())) == 1, proc.stderr + msg.read_text()


# ---- review fix: git has not cleaned the message when commit-msg runs; the status comments and the -v diff are not the message ----------

def edit_with(tmp_path, subject="edited subject"):
    editor = tmp_path / "editor.sh"
    editor.write_text(f"#!/bin/sh\n{{ echo '{subject}'; cat \"$1\"; }} > \"$1.new\" && mv \"$1.new\" \"$1\"\n", encoding="utf-8", newline="\n")
    editor.chmod(0o755)
    return '"' + str(editor).replace("\\", "/") + '"'


def commit_in_editor(repo, tmp_path, *flags, **extra):
    return repo.git("commit", "-q", *flags, env=env(repo, GIT_EDITOR=edit_with(tmp_path), **extra), check=False)


def test_a_verbose_commit_staging_a_file_that_says_generated_with_claude_stays_a_persons(hooked, tmp_path):
    stage(hooked, {"notes.md": "Generated with [Claude Code]\n"})
    proc = commit_in_editor(hooked, tmp_path, "-v")
    assert proc.returncode == 0, proc.stderr
    assert "names an AI" not in proc.stderr and the_trailer(hooked)["who"] == "human"
    valid_in_ci(hooked)


def test_a_staged_file_named_like_an_ai_credit_does_not_make_the_commit_an_agents(hooked, tmp_path):
    stage(hooked, {"notes generated with copilot.md": "plain notes\n"})
    proc = commit_in_editor(hooked, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "names an AI" not in proc.stderr and the_trailer(hooked)["who"] == "human"
    valid_in_ci(hooked)


@pytest.mark.parametrize("flags", [[], ["-v"]])
def test_a_real_ai_co_author_line_still_triggers_the_agent_check_in_the_editor_flow(hooked, tmp_path, flags):
    stage(hooked, {"a.py": CLEAN})
    proc = commit_in_editor(hooked, tmp_path, *flags, "-m", f"add a\n\n{CLAUDE}")
    assert proc.returncode == 0, proc.stderr
    assert the_trailer(hooked)["who"].startswith("agent")


def test_a_comment_line_kept_by_cleanup_verbatim_is_seen_by_ci_on_the_recorded_message(hooked):
    topic(hooked)
    stage(hooked, {"a.py": CLEAN})
    proc = hooked.git("commit", "-q", "--cleanup=verbatim", "-m", "add a\n\n# Generated with Claude", env=env(hooked), check=False)
    assert proc.returncode == 0, proc.stderr
    assert the_trailer(hooked)["who"] == "human"                       # the hook reads the message as git will clean it
    (found,) = trailer_findings(ci_json(hooked))                       # ci reads the message as recorded
    assert found["rule"] == "gate.trailer_mismatch" and "human" in found["message"]


def test_the_comment_character_of_the_repository_is_honoured_when_cleaning_the_message(hooked, tmp_path):
    hooked.git("config", "core.commentChar", ";")
    stage(hooked, {"notes generated with copilot.md": "plain notes\n"})
    proc = commit_in_editor(hooked, tmp_path)
    assert proc.returncode == 0, proc.stderr
    assert "names an AI" not in proc.stderr and the_trailer(hooked)["who"] == "human"
