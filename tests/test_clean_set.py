"""The clean set (eval/clean_set.json): chosen by a written rule, pinned, large enough, and published by docs/ACCURACY.md."""
import importlib.util
import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "eval" / "clean_set.json").read_text(encoding="utf-8"))
REPOS, RULE = DATA["repositories"], DATA["rule"]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


pin = load("eval/tools/pin_clean.py", "pin_clean_under_test")
acc = load("scripts/gen_accuracy.py", "gen_accuracy_under_test")


# ---- the data file

def test_the_set_is_large_enough_and_pinned():
    assert len(REPOS) >= 25
    assert len({e["id"] for e in REPOS}) == len({e["repo"].lower() for e in REPOS}) == len(REPOS)
    for e in REPOS:
        assert re.fullmatch(r"[0-9a-f]{40}", e["sha"]) and e["tag"] and e["chosen"], e
    groups = [pin.group_of(e["language"], RULE["groups"]) for e in REPOS]
    assert None not in groups and set(groups) == set(RULE["groups"])
    assert all(groups.count(g) >= 5 for g in RULE["groups"]), groups


def test_the_file_says_where_the_ranking_came_from_and_when():
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", RULE["written"]) and "ecosyste.ms" in RULE["source"] and RULE["known_before"]
    assert all(p["reason"] and p["package"] and p["rank"] for p in DATA["passed_over"])


def test_every_training_case_and_every_snapshot_is_for_the_pinned_commit():
    by_id = {e["id"]: e for e in REPOS}
    cases = {d.name: tomllib.loads((d / "case.toml").read_text(encoding="utf-8")) for d in (ROOT / "eval" / "corpus").glob("clean-*")}
    assert cases and set(cases) <= set(by_id)                          # the others are holdout cases, which no test names
    for cid, case in cases.items():
        assert case["sha"] == by_id[cid]["sha"] and case["repo"] == f"https://github.com/{by_id[cid]['repo']}", cid
    for cid, e in by_id.items():
        assert json.loads((ROOT / "eval" / "snapshots" / f"{cid}.json").read_text(encoding="utf-8"))["_meta"]["sha"] == e["sha"], cid


# ---- the selection script

def package(repo="o/r", version="1.2.0", **meta):
    return {"name": repo.split("/")[1], "repository_url": f"https://github.com/{repo}", "latest_release_number": version,
            "repo_metadata": {"language": "Rust", "size": 100, "archived": False, **meta}}


def small(per_group=2):
    return {"rule": {**RULE, "per_group": per_group, "groups": {"rust": RULE["groups"]["rust"]}}, "repositories": [], "passed_over": []}


def test_the_rule_takes_the_first_packages_that_qualify_and_records_why_it_passed_over_the_rest():
    ranking = [package("a/big", size=RULE["max_size_kb"] + 1), package("a/old", archived=True), package("a/c", language="C"),
               {**package("x/y"), "repository_url": "https://gitlab.com/x/y"}, package("a/untagged", version="9.9.9"),
               package("a/first"), package("A/same-owner"), package("a/first"), package("b/second"), package("c/never-reached")]
    data = small()
    added = pin.select(data, fetch=lambda registry: ranking, tags=lambda repo: {"v1.2.0": "f" * 40})
    assert [(e["id"], e["repo"], e["tag"], e["sha"]) for e in added] == [
        ("clean-rs-first", "a/first", "v1.2.0", "f" * 40), ("clean-rs-second", "b/second", "v1.2.0", "f" * 40)]
    assert data["repositories"] == added
    assert [p["reason"] for p in data["passed_over"]] == [
        f"larger than {RULE['max_size_kb']} KB", "archived", "its main language is C", "not hosted on github.com",
        "no tag for its latest release 9.9.9", "its owner already has a repository in this language"]


def test_a_ranking_that_is_too_short_stops_with_a_message_instead_of_a_smaller_set():
    with pytest.raises(SystemExit, match="rust: the ranking gave 1 of 2"):
        pin.select(small(), fetch=lambda registry: [package()], tags=lambda repo: {"1.2.0": "f" * 40})


@pytest.mark.parametrize("tags,version,want", [
    ({"v1.2.0": "", "1.2.0": ""}, "1.2.0", "1.2.0"), ({"REL42.7.1": ""}, "42.7.1", "REL42.7.1"), ({"v_2.0.1": ""}, "2.0.1", "v_2.0.1"),
    ({"v11.2.0": ""}, "1.2.0", None), ({"v1.2.0-rc1": ""}, "1.2.0", None), ({"v0.1.2.0": ""}, "1.2.0", None)],
    ids=["shortest", "prefix", "underscore", "longer-number", "pre-release", "longer-version"])
def test_a_release_is_matched_to_its_own_tag(tags, version, want):
    assert pin.release_tag(tags, version) == want


def test_a_case_file_that_exists_is_never_rewritten(tmp_path, monkeypatch, capsys):
    # an existing case can hold label decisions of the maintainer; writing it again would lose them
    monkeypatch.setattr(pin, "HERE", tmp_path)
    monkeypatch.setattr(pin, "CLEAN_SET", tmp_path / "clean_set.json")
    entry = {"id": "clean-go-chi", "repo": "go-chi/chi", "tag": "v1", "sha": "a" * 40, "language": "go", "chosen": "by hand"}
    (tmp_path / "clean_set.json").write_text(json.dumps({"rule": RULE, "repositories": [entry], "passed_over": []}), encoding="utf-8")
    assert pin.main([]) == 0
    case = tmp_path / "corpus" / "clean-go-chi" / "case.toml"
    assert tomllib.loads(case.read_text(encoding="utf-8"))["sha"] == "a" * 40
    case.write_text("decided = true\n", encoding="utf-8")
    assert pin.main([]) == 0 and case.read_text(encoding="utf-8") == "decided = true\n"


# ---- docs/ACCURACY.md

def board(**train):
    rule = {"tp": 4, "fp": 0, "fn": 0, "over": 0, "under": 0, "precision": 1.0, "recall": 1.0}
    zero = {"false_block_clean": 0, "unexpected_block": 0, "crashes": 0, "gate_errors": 0, "agent_softer": 0, "fn": 0, "fp": 0,
            "over": 0, "under": 0}
    return {"tool_version": "9.9.9", "python": "3.12.0", "date": "2030-01-02",
            "train": {"total_cases": 4, "cases": {"real": 4}, "rules": {"x.y": rule}, "overall": zero, "failures": {}, **train},
            "holdout": {"total_cases": 10, "failing_cases": 3, "cases": {"real": 10}, "failures": {"FN": 4}, "overall": {"agent_softer": 0},
                        "by_rule": {"x.y": {"missed": 4}}}}


ROW = {"id": "clean-go-mux", "repo": "https://github.com/gorilla/mux", "sha": "b" * 40, "language": "go", "lines": 2000,
       "actions": {"block": 1, "warn": 3}, "rules": {"code.todo": 3, "x.y": 1}}


def test_the_page_lists_each_repository_with_its_commit_and_the_rate_per_1000_lines():
    text = acc.page(board(clean_repositories=[ROW]), DATA)
    assert f"| [gorilla/mux](https://github.com/gorilla/mux) v1.8.1 | go | `{'b' * 40}` | 2000 | 1 | 0 | 3 | 2.000 |" in text
    assert "| `code.todo` | 3 | 1.500 |" in text and "| `x.y` | 1 | 0.500 |" in text
    assert "aigate-lite 9.9.9 on Python 3.12.0 on 2030-01-02" in text
    assert "x.y missed 4" in text[text.index("## Known misses"):]
    assert text.index("## Holdout") < text.index("## Clean repositories") < text.index("## Per rule")


def test_the_page_says_so_when_the_scoreboard_has_no_results_per_repository():
    assert "there is no table yet" in acc.page(board(), DATA)


def test_the_page_names_no_holdout_case():
    text = acc.page(board(clean_repositories=[ROW]), DATA)
    assert not re.search(r"\bh\d+-", text) and "jinja" not in text


def test_a_hand_edited_number_fails_the_check(tmp_path, monkeypatch, capsys):
    page = tmp_path / "ACCURACY.md"
    monkeypatch.setattr(acc, "PAGE", page)
    assert acc.main(["--check"]) == 1                                   # missing
    want = acc.page(json.loads(acc.BOARD.read_text(encoding="utf-8")), DATA)
    page.write_text(want, encoding="utf-8")
    assert acc.main(["--check"]) == 0
    page.write_text(re.sub(r"(\d+) of (\d+) cases pass", r"\2 of \2 cases pass", want, count=1), encoding="utf-8")
    assert acc.main(["--check"]) == 1
    assert "docs/ACCURACY.md is out of date" in capsys.readouterr().err


def test_a_stranger_with_another_python_and_day_reproduces_the_page(tmp_path, monkeypatch, capsys):
    page, mine = tmp_path / "ACCURACY.md", tmp_path / "scoreboard.json"
    monkeypatch.setattr(acc, "PAGE", page)
    monkeypatch.setattr(acc, "BOARD", mine)
    page.write_text(acc.page(board(clean_repositories=[ROW]), DATA), encoding="utf-8")
    mine.write_text(json.dumps({**board(clean_repositories=[ROW]), "python": "3.14.1+local", "date": "2031-02-03"}), encoding="utf-8")
    assert acc.main(["--reproduce"]) == 0
    out = capsys.readouterr().out
    assert "every number" in out and "published: Python 3.12.0 on 2030-01-02" in out and "this run:  Python 3.14.1+local on 2031-02-03" in out


def test_a_number_that_differs_is_shown_next_to_the_published_one(tmp_path, monkeypatch, capsys):
    page, mine = tmp_path / "ACCURACY.md", tmp_path / "scoreboard.json"
    monkeypatch.setattr(acc, "PAGE", page)
    monkeypatch.setattr(acc, "BOARD", mine)
    page.write_text(acc.page(board(clean_repositories=[ROW]), DATA), encoding="utf-8")
    other = board(clean_repositories=[{**ROW, "actions": {"block": 1, "warn": 4}}])
    mine.write_text(json.dumps({**other, "python": "3.14.1"}), encoding="utf-8")
    assert acc.main(["--reproduce"]) == 1
    got = capsys.readouterr().out.splitlines()
    assert [ln[:2] for ln in got if ln.startswith(("- ", "+ "))] == ["- ", "+ "]      # one row, and not the line with the Python version
    assert any("| 2.000 |" in ln for ln in got if ln.startswith("- ")) and any("| 2.500 |" in ln for ln in got if ln.startswith("+ "))


def test_reproduce_says_so_when_there_is_no_published_page(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acc, "PAGE", tmp_path / "ACCURACY.md")
    assert acc.main(["--reproduce"]) == 1
    assert "docs/ACCURACY.md is missing" in capsys.readouterr().err


def test_the_readme_and_the_docs_index_link_to_the_page():
    assert "docs/ACCURACY.md" in (ROOT / "README.md").read_text(encoding="utf-8")
    index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    assert "(ACCURACY.md)" in index and "(SECURITY-MODEL.md)" in index


# ---- the scoreboard

def test_the_scoreboard_records_each_training_repository_and_names_none_of_the_holdout():
    ev = load("eval/run.py", "eval_run_clean_set_test")

    class Case:
        id, family, contested, must_fire, must_not_fire = "clean-x", "clean", False, [], []
        meta = {"repo": "https://github.com/o/x", "sha": "c" * 40, "language": "go"}

    found = {"rule": "code.todo", "action": "warn", "path": "a.go", "line": 1, "allowed": None}
    res = {"findings": [found, {**found, "allowed": "allow entry"}], "data": {"stats": {"added": 10}}}
    rows = ev.clean_repositories([Case], {("clean-x", "person"): res})
    assert rows == [{"id": "clean-x", "repo": "https://github.com/o/x", "sha": "c" * 40, "language": "go", "lines": 10,
                     "actions": {"warn": 1}, "rules": {"code.todo": 1}}]
    done = {"failing": [], "clean_repositories": rows, "total_cases": 1}
    made = ev.build_board("1", 1, 1.0, done, done, True)
    assert made["train"]["clean_repositories"] == rows and "clean_repositories" not in made["holdout"]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", made["date"])
