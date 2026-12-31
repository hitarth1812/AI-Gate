"""`aigate-lite replay`: what the gate would have stopped in a repository's own history. A report: it changes nothing, never fails because
of what it found, and judges every commit alone, as `check --range C^..C` does, by the commit's own author and trailers."""
import hashlib
import json
import os
import re
import subprocess

import pytest

from conftest import ROOT, aigate

AI = "\n\nCo-Authored-By: Claude <noreply@anthropic.com>"
AWS = "AKIA" + "qwertyuiopasdfgh".upper()
PASSWORD = "hG7!kq" + "Z2pLx9Wv"
EVAL = "def run(code):\n    return eval(code)\n"
FORMATS = ("text", "json", "md")


def commit(repo, subject, files, day=1, env=None):
    for rel, text in files.items():
        repo.write(rel, text)
    repo.add()
    when = f"2026-0{1 + day // 28}-{1 + day % 28:02d}T12:00:00+00:00"
    repo.git("commit", "-q", "--no-verify", "-m", subject, env={"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when, **(env or {})})
    return repo.git("rev-parse", "HEAD").stdout.strip()


@pytest.fixture
def history(repo):
    """The fixture's first commit, then: clean, eval by a person, clean, eval by an agent, a key by a person, clean."""
    repo.sha = {"clean1": commit(repo, "Add a", {"a.py": "x = 1\n"}, 2), "person": commit(repo, "Add a runner", {"app/run.py": EVAL}, 3),
                "clean2": commit(repo, "Add b", {"b.py": "y = 2\n"}, 4),
                "agent": commit(repo, "Add another runner" + AI, {"app/other.py": EVAL}, 5),
                "key": commit(repo, "Add keys", {"cfg/keys.py": f'KEY = "{AWS}"\n'}, 6),
                "clean3": commit(repo, "Add c", {"c.py": "z = 3\n"}, 7)}
    return repo


def replay(repo, *args, env=None, code=0):
    proc = repo.run("replay", *args, env=env)
    assert proc.returncode == code, (proc.returncode, proc.stdout, proc.stderr)
    return proc


def report(repo, *args, env=None):
    return json.loads(replay(repo, "--format", "json", *args, env=env).stdout)


def stopped(rep):
    return {c["commit"]: c for c in rep["stopped"]}


# ------------------------------------------------------------------------------------------------ what it finds


def test_the_bad_commits_are_named_and_the_clean_ones_are_not(history):
    rep, sha = report(history), history.sha
    assert set(stopped(rep)) == {sha["person"], sha["agent"], sha["key"]}
    assert [c["commit"] for c in rep["stopped"]] == [sha["key"], sha["agent"], sha["person"]]         # most serious first, then newest
    assert rep["commits"] == {"selected": 7, "checked": 6, "stopped": 3, "not_checked": 1}
    assert rep["stopped_by"] == {"person": 2, "agent": 1}
    assert {r["rule"]: r["commits"] for r in rep["by_rule"]} == {"security.eval": 2, "secrets.hardcoded": 1}
    assert (rep["oldest"], rep["newest"]) == ("2026-01-03", "2026-01-08")


def test_who_made_a_commit_never_comes_from_the_shell(history):
    plain = report(history)
    for env in ({"CLAUDECODE": "1"}, {"AI_AGENT": "x"}, {"AIGATE_PROVENANCE": "agent"}, {"AIGATE_PROVENANCE": "human"},
                {"GIT_AUTHOR_NAME": "me (aider)"}, {"AIGATE_ALLOW": "security.eval,secrets.hardcoded"}, {"AIGATE_SKIP": "1"},
                {"AIGATE_SCOPE": "nothing/**"}):
        rep = report(history, env=env)
        assert rep["stopped"] == plain["stopped"] and rep["stopped_by"] == {"person": 2, "agent": 1}, env
    who = {c["commit"]: c["who"]["kind"] for c in plain["stopped"]}
    assert who == {history.sha["person"]: "person", history.sha["agent"]: "agent", history.sha["key"]: "person"}


def test_a_variable_the_config_names_for_an_agent_does_not_count_either(history):
    history.write(".aigate/lite.toml", '[provenance]\nagent_env = ["MY_BOT"]\n')
    assert report(history, env={"MY_BOT": "1"})["stopped_by"] == {"person": 2, "agent": 1}


def test_the_task_scope_of_today_does_not_judge_old_commits(history):
    before = report(history)["stopped"]
    assert history.run("scope", "set", "docs/**").returncode == 0
    assert report(history)["stopped"] == before


def test_a_merge_commit_is_not_replayed(history):
    history.git("checkout", "-q", "-b", "topic", history.sha["clean3"])
    side = commit(history, "Side", {"side.py": EVAL}, 8)
    history.git("checkout", "-q", "main")
    commit(history, "Main", {"main.py": "m = 1\n"}, 9)
    history.git("merge", "-q", "--no-ff", "-m", "Merge topic", "topic")
    merge = history.git("rev-parse", "HEAD").stdout.strip()
    rep = report(history)
    assert rep["commits"]["selected"] == 9 and side in stopped(rep) and merge not in json.dumps(rep)


def test_a_first_commit_is_counted_as_not_checked(history):
    root = history.git("rev-list", "--max-parents=0", "HEAD").stdout.strip()
    rep = report(history)
    assert [(s["commit"], s["reason"]) for s in rep["not_checked"]] == [(root, "no_parent")]
    assert "not checked: 1 commit (the first commit of a history has nothing to compare it with)" in replay(history).stdout


def test_a_shallow_clone_says_which_commit_it_could_not_judge(history, tmp_path):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "3", history.path.as_uri(), str(clone)], check=True, capture_output=True)
    history.path = clone
    rep = report(history)
    assert rep["commits"] == {"selected": 3, "checked": 2, "stopped": 1, "not_checked": 1}
    assert [(s["commit"], s["reason"]) for s in rep["not_checked"]] == [(history.sha["agent"], "shallow")]
    assert "not checked: 1 commit (its parent is not in this shallow clone: git fetch --unshallow)" in replay(history).stdout


def test_last_and_range(history):
    assert report(history, "--last", "2")["commits"] == {"selected": 2, "checked": 2, "stopped": 1, "not_checked": 0}
    assert report(history, "--last", "5000")["commits"]["selected"] == 7
    ranged = report(history, "--range", f"{history.sha['person']}..{history.sha['agent']}")
    assert set(stopped(ranged)) == {history.sha["agent"]} and ranged["commits"]["selected"] == 2
    empty = report(history, "--range", "HEAD..HEAD")
    assert empty["commits"] == {"selected": 0, "checked": 0, "stopped": 0, "not_checked": 0} and empty["oldest"] is None
    assert "no commit was checked" in replay(history, "--range", "HEAD..HEAD").stdout


@pytest.mark.parametrize("args", [("--last", "0"), ("--last", "-3"), ("--last", "x"), ("--last", "2", "--range", "HEAD~1..HEAD"),
                                  ("--max-seconds", "-1"), ("--max-seconds", "nan"), ("--format", "sarif"), ("--range", "no-such..HEAD")])
def test_a_wrong_argument_is_exit_2_with_one_line(history, args):
    proc = replay(history, *args, code=2)
    assert proc.stdout == "" and "aigate-lite:" in proc.stderr and "Traceback" not in proc.stderr


def test_a_repository_without_commits_and_a_folder_without_a_repository(repo, tmp_path):
    repo.git("update-ref", "-d", "HEAD")
    assert "no commits yet" in replay(repo, code=2).stderr
    (tmp_path / "plain").mkdir()
    repo.path = tmp_path / "plain"
    assert "not inside a git repository" in replay(repo, code=2).stderr


def test_a_detached_head_works(history):
    history.git("checkout", "-q", "--detach", history.sha["agent"])
    assert set(stopped(report(history))) == {history.sha["person"], history.sha["agent"]}


# ------------------------------------------------------------------------------------------------ it changes nothing


def fingerprints(repo):
    out = {}
    for folder, _dirs, files in os.walk(repo.path):
        for name in files:
            p = os.path.join(folder, name)
            with open(p, "rb") as fh:
                out[os.path.relpath(p, repo.path)] = hashlib.sha256(fh.read()).hexdigest()
    return out


@pytest.mark.parametrize("args", [(), ("--online",), ("--format", "json"), ("--format", "md", "-v")])
def test_a_dirty_tree_stays_as_it_is_to_the_byte(history, args):
    history.write("a.py", "x = 'staged'\n")
    history.add("a.py")
    history.write("a.py", "x = 'changed again'\n")
    history.write("untracked.py", EVAL)
    history.write(".env", "TOKEN=abc\n")
    status, before = history.git("status", "--porcelain").stdout, fingerprints(history)
    replay(history, *args)
    assert fingerprints(history) == before                                          # work tree, index, hooks, refs, every object
    assert history.git("status", "--porcelain").stdout == status


def test_the_state_of_the_work_tree_does_not_change_the_answer(history):
    before = report(history)["stopped"]
    history.write("a.py", EVAL)
    history.write("app/run.py", "")
    history.add()
    history.write(".env", "TOKEN=abc\n")
    assert report(history)["stopped"] == before


def test_configured_commands_never_run(history):
    history.write(".aigate/lite.toml", '[[commands]]\nname = "t"\nrun = "git tag ran-by-replay"\nstage = "push"\n'
                                       '[[commands]]\nname = "c"\nrun = "git tag ran-by-replay-too"\nstage = "commit"\n')
    assert history.run("trust").returncode == 0
    rep = report(history)
    assert rep["commits"]["checked"] == 6 and not history.git("tag").stdout.strip()


def test_the_config_of_today_judges_every_commit_and_no_baseline_does(history):
    history.write(".aigate/baseline.json", "")
    assert history.run("baseline", "--include-secrets").returncode == 0
    history.commit("Add a baseline")
    assert report(history, "--range", f"HEAD~7..{history.sha['clean3']}")["commits"]["stopped"] == 3
    history.write(".aigate/lite.toml", '[rules]\n"security.eval" = "off"\n')                          # in the work tree only
    rep = report(history)
    assert set(stopped(rep)) == {history.sha["key"]} and rep["config"] == ".aigate/lite.toml"


# ------------------------------------------------------------------------------------------------ the same answer as `check`


def test_it_stops_a_commit_exactly_when_check_does(history, tmp_path):
    long = "".join(f"def f{i}(a):\n    if a:\n        return {i}\n    return a\n\n\n" for i in range(120))
    test = "from a import x\n\n\ndef test_x():\n    assert x == 1\n"
    commit(history, "Add a test", {"tests/test_a.py": test + "\n\ndef test_y():\n    assert x < 2\n"}, 8)
    commit(history, "Remove a test", {"tests/test_a.py": test}, 9)
    commit(history, "Remove more" + AI, {"tests/test_a.py": "from a import x\n"}, 10)
    commit(history, "Big file", {"big.py": long}, 11)
    commit(history, "Big file again" + AI, {"big2.py": long}, 12)
    commit(history, "Workflow" + AI, {".github/workflows/ci.yml": "on: push\n"}, 13)
    commit(history, "Workflow by hand", {".github/workflows/cd.yml": "on: push\n"}, 14)
    commit(history, "Needs a package", {"requirements.txt": "requests==2.32.3\nno-such-package-zzz==1.0\n"}, 15)
    commit(history, "aider's work", {"d.py": EVAL}, 16, env={"GIT_AUTHOR_NAME": "Dev (aider)"})
    config = tmp_path / "today.toml"
    for text in ("", '[rules]\n"security.eval" = "warn"\n"tests.*" = "block"\n\n[paths]\nforbidden = ["big.py"]\n'):
        config.write_text(text, encoding="utf-8", newline="\n")
        history.write(".aigate/lite.toml", text)
        rep = report(history)
        got, checked = stopped(rep), rep["commits"]["checked"]
        shas = history.git("rev-list", "--no-merges", "HEAD").stdout.split()[:-1]
        assert checked == len(shas) == 15
        for sha in shas:
            proc = history.run("check", "--range", f"{sha}^..{sha}", "--offline", "--no-commands", "--config", str(config), "--format", "json")
            one = json.loads(proc.stdout)
            assert (sha in got) == (proc.returncode == 1), (sha, one["verdict"])
            if sha in got:
                mine = {(f["rule"], f["path"], f["line"], f["action"], f["fingerprint"]) for f in got[sha]["findings"]}
                assert mine == {(f["rule"], f["path"], f["line"], f["action"], f["fingerprint"]) for f in one["findings"] if not f["allowed"]}
                assert (got[sha]["verdict"], got[sha]["risk"]) == (one["verdict"], one["risk"])
        assert 4 <= len(got) < checked


# ------------------------------------------------------------------------------------------------ time, errors, memory


def test_when_the_time_runs_out_the_rest_is_reported_as_not_checked(history):
    rep = report(history, "--max-seconds", "0.000001")
    assert rep["timed_out"] is True and rep["commits"]["checked"] + rep["commits"]["not_checked"] == 7
    assert rep["commits"]["not_checked"] >= 6 and {"time"} <= {s["reason"] for s in rep["not_checked"]}
    assert "the time limit" in replay(history, "--max-seconds", "0.000001").stdout
    full = report(history, "--max-seconds", "0")
    assert full["timed_out"] is False and full["commits"]["checked"] == 6


def in_process(repo, monkeypatch, *args):
    monkeypatch.chdir(repo.path)
    for k in list(os.environ):
        if k.startswith("AIGATE_") or k in aigate.BUILTIN_AGENT_ENV:
            monkeypatch.delenv(k)
    for k, v in repo.env.items():
        if k.startswith("AIGATE_"):
            monkeypatch.setenv(k, v)
    return aigate.main(["replay", *args])


def test_an_internal_error_is_not_a_pass_and_does_not_end_the_replay(history, monkeypatch, capsys):
    real = aigate._run_check

    def broken(args, *rest):
        if args.past[2][2] == history.sha["clean2"]:
            raise ValueError("boom")
        return real(args, *rest)
    monkeypatch.setattr(aigate, "_run_check", broken)
    assert in_process(history, monkeypatch, "--format", "json") == 0
    rep = json.loads(capsys.readouterr().out)
    assert [(s["commit"], s["reason"]) for s in rep["not_checked"] if s["reason"] != "no_parent"] == [(history.sha["clean2"], "error")]
    assert rep["commits"]["checked"] == 5 and rep["commits"]["stopped"] == 3


def test_a_checker_that_fails_makes_the_commit_not_checked_too(history, monkeypatch, capsys):
    def boom(ctx):
        raise ValueError("no")
    monkeypatch.setattr(aigate, "CHECKERS", [aigate.Checker("check_boom", None, False, boom)])
    assert in_process(history, monkeypatch) == 0
    out = capsys.readouterr().out
    assert "no commit was checked" in out and "internal error" in out and "would have stopped" not in out


def test_ctrl_c_reports_what_was_checked(history, monkeypatch, capsys):
    real, seen = aigate._run_check, []

    def interrupted(args, *rest):
        seen.append(1)
        if len(seen) == 4:
            raise KeyboardInterrupt
        return real(args, *rest)
    monkeypatch.setattr(aigate, "_run_check", interrupted)
    assert in_process(history, monkeypatch, "--format", "json") == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["interrupted"] is True and rep["commits"] == {"selected": 7, "checked": 3, "stopped": 2, "not_checked": 4}
    assert {s["reason"] for s in rep["not_checked"]} == {"interrupted"}


def test_nothing_is_kept_from_one_commit_to_the_next(history, monkeypatch, capsys):
    real, sizes, repos = aigate._run_check, [], set()

    def watched(args, *rest):
        repo = args.past[0]
        repos.add(id(repo))
        sizes.append((len(repo._blobs), len(aigate._PERSON_TEST)))
        return real(args, *rest)
    monkeypatch.setattr(aigate, "_run_check", watched)
    assert in_process(history, monkeypatch, "--format", "json") == 0
    capsys.readouterr()
    assert len(sizes) == 6 and set(sizes) == {(0, 0)} and len(repos) == 1                   # one git reader for the whole run


# ------------------------------------------------------------------------------------------------ the report


def test_the_text_report(history):
    out = replay(history, env={"COLUMNS": "100", "PYTHONIOENCODING": "utf-8"}).stdout.splitlines()
    short = {k: v[:8] for k, v in history.sha.items()}
    assert out[0] == f"aigate-lite {aigate.__version__} · replay · 6 commits · 2026-01-03 to 2026-01-08 · offline"
    assert out[1] == "would have stopped 3 of 6 commits (50%): 2 by a person, 1 by an AI agent"
    assert out[2] == "" and out[3] == f"  {short['key']}  2026-01-07  Add keys"
    assert re.match(r"      BLOCK  secrets\.hardcoded  cfg/keys\.py:1 +AWS access key ID \(AKIA…GH\)$", out[4]), out[4]
    assert "by rule:  security.eval 2 · secrets.hardcoded 1" in out
    assert "package checks did not run (use --online)" in out
    assert "These commits are already in your history, so some stops may be fine as they are." in out
    assert out[-1] == "next: aigate-lite setup"
    assert history.run("setup").returncode == 0
    assert replay(history).stdout.splitlines()[-1] == "next: aigate-lite explain security.eval"


def test_no_line_has_a_count_of_zero(repo):
    commit(repo, "Add a runner", {"app/run.py": EVAL}, 3)
    out = replay(repo, "--last", "1").stdout
    assert "would have stopped 1 of 1 commit (100%): 1 by a person\n" in out and "agent" not in out and "not checked" not in out


def test_when_nothing_would_have_stopped_it_says_so_in_one_line(repo):
    commit(repo, "Add a", {"a.py": "x = 1\n"}, 2)
    commit(repo, "Add b", {"b.py": "x = 2\n"}, 3)
    out = replay(repo, "--last", "2").stdout.splitlines()
    assert out[1:] == ["nothing would have been stopped", "package checks did not run (use --online)"]
    md = replay(repo, "--last", "2", "--format", "md").stdout
    assert "nothing would have been stopped" in md and "next:" not in md


def test_long_lists_are_cut_and_v_shows_everything(repo):
    many = "".join(f"def run{i}(code):\n    return eval(code + '{i}')\n\n\n" for i in range(5))
    for i in range(12):
        commit(repo, f"Runner {i}", {f"app/run{i}.py": many}, i + 2)
    out = replay(repo).stdout
    assert out.count("FIX ") == 30 and out.count("      ... and 2 more (use -v)") == 10 and "\n  ... and 2 more (use -v)\n" in out
    full = replay(repo, "-v").stdout
    assert full.count("FIX ") == 60 and "more (use -v)" not in full
    assert replay(repo, "--format", "md").stdout.count("FIX") == 30
    assert "by rule:  security.eval 12\n" in out                                                     # commits, not findings


def test_online_says_that_the_data_is_of_today(history):
    commit(history, "Needs a package", {"requirements.txt": "no-such-package-zzz==1.0\n"}, 9)
    out = replay(history, "--online").stdout
    assert "· online" in out.splitlines()[0].replace(" - online", " · online")
    assert "registry and vulnerability data are of today, not of the time of the commit" in out and "did not run" not in out
    assert report(history, "--online")["offline"] is False and report(history)["offline"] is True
    assert report(history, "--online", env={"AIGATE_OFFLINE": "1"})["offline"] is True


def test_no_format_prints_a_whole_secret(repo):
    url = "postgres://admin:" + PASSWORD + "@db.prod.acme.net/x"
    commit(repo, f"Rotate {AWS} and use {url}", {"cfg/keys.py": f'KEY = "{AWS}"\n# TODO remove {AWS}\nDB_PASSWORD = "{PASSWORD}"\nURL = "{url}"\n'}, 2)
    commit(repo, "Fix it" + AI, {"tests/test_k.py": f'import pytest\n\n\n@pytest.mark.skip(reason="{AWS}")\ndef test_a():\n    assert run("{AWS}") == "{PASSWORD}"\n'}, 3)
    for fmt in FORMATS:
        for extra in ((), ("-v",)):
            out = replay(repo, "--format", fmt, *extra).stdout
            assert "secrets.hardcoded" in out and AWS not in out and PASSWORD not in out, fmt


def test_a_strange_subject_cannot_change_the_report(repo):
    commit(repo, "Zażółć \x1b[31mred\x1b[0m \x07 日本語 `@someone` <img src=x> | #12 " + "long " * 60, {"app/run.py": EVAL}, 2)
    for enc in ("utf-8", "cp1252"):
        for fmt in FORMATS:
            proc = replay(repo, "--format", fmt, env={"PYTHONIOENCODING": enc, "COLUMNS": "80"})
            assert not re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]", proc.stdout), (enc, fmt)
            assert "Traceback" not in proc.stderr
    text = replay(repo, env={"PYTHONIOENCODING": "utf-8", "COLUMNS": "80"}).stdout
    line = next(ln for ln in text.splitlines() if "日本語" in ln)
    assert len(line) <= 80 and line.endswith("…")
    md = replay(repo, "--format", "md", env={"PYTHONIOENCODING": "utf-8"}).stdout
    row = next(ln for ln in md.splitlines() if "日本語" in ln)
    outside = "".join(row.split("`")[::2])                                          # what Markdown would act on
    assert row.count("`") % 2 == 0 and "@" not in outside and "<" not in outside and "#" not in outside


def test_the_json_document(history):
    rep = report(history)
    assert (rep["schema"], rep["schema_version"], rep["tool"], rep["kind"]) == (1, 1, "aigate-lite", "replay")
    assert set(rep) == {"tool", "version", "schema", "schema_version", "kind", "author", "url", "tool_info", "label", "config", "offline", "max_seconds",
                        "timed_out", "interrupted", "commits", "oldest", "newest", "stopped_by", "by_rule", "stopped", "not_checked", "notes", "stats"}
    one = rep["stopped"][0]
    assert set(one) == {"commit", "date", "subject", "who", "verdict", "escalated", "risk", "findings"}
    check = json.loads(history.run("check", "--range", "HEAD~2..HEAD~1", "--offline", "--format", "json").stdout)
    assert set(one["findings"][0]) == set(check["findings"][0])
    assert set(rep["by_rule"][0]) == {"rule", "commits", "findings"} and set(rep["not_checked"][0]) == {"commit", "reason", "detail"}


def test_the_markdown_report_has_the_same_content(history):
    out = replay(history, "--format", "md").stdout
    assert out.startswith("### aigate-lite replay") and "would have stopped 3 of 6 commits (50%): 2 by a person, 1 by an AI agent" in out
    assert history.sha["key"][:8] in out and "`secrets.hardcoded`" in out and "by rule" in out and "not checked: 1 commit" in out


def test_progress_is_for_a_terminal_only(history):
    assert replay(history).stderr == ""


def test_an_agent_may_run_it(history):
    payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(history.path),
               "tool_input": {"command": "aigate-lite replay --last 20 --format json"}}
    proc = history.run("agent-hook", "claude-code", input=json.dumps(payload), env={"CLAUDECODE": "1"})
    assert proc.returncode == 0 and proc.stdout == "", proc.stderr
    assert report(history, env={"CLAUDECODE": "1"})["commits"]["checked"] == 6


def test_the_pages_describe_it():
    for name in ("docs/USAGE.md", "docs/CONTRACT.md", "README.md", "CHANGELOG.md"):
        assert "aigate-lite replay" in (ROOT / name).read_text(encoding="utf-8"), name
    quick = (ROOT / "README.md").read_text(encoding="utf-8").split("## Quick start")[1]
    assert quick.index("aigate-lite replay") < quick.index("aigate-lite setup")


def test_a_strange_file_name_cannot_change_the_report(repo):
    blob = repo.git("hash-object", "-w", "--stdin", input=EVAL).stdout.strip()
    # Windows cannot hold a file with this name, but a commit made elsewhere can
    repo.git("-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", f"100644,{blob},app/a\x1b[31m`@x\x07.py")
    repo.git("commit", "-q", "--no-verify", "-m", "Add a file")
    for fmt in FORMATS:
        out = replay(repo, "--last", "1", "--format", fmt, env={"PYTHONIOENCODING": "utf-8"}).stdout
        assert "security.eval" in out and not re.search(r"[\x00-\x09\x0b-\x1f\x7f]", out), fmt
        assert fmt != "md" or "@" not in "".join(out.split("`")[::2])
