"""The evaluation harness (eval/run.py) and its corpus: structure, hygiene and the scoring rules.
No test here runs the gate over the whole corpus (that is `py eval/run.py --check`, a CI step); the scoring is tested with
fabricated results so it takes milliseconds. The few tests that run the gate run ONE case or one tiny repository."""
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tomllib
import zlib

import pytest

from conftest import ROOT
from test_release_workflow import load_release_check

EVAL = ROOT / "eval"
spec = importlib.util.spec_from_file_location("eval_run", EVAL / "run.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

CASES = ev.load_cases()
HIDDEN = {"\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u2060", "\ufeff", "\u00ad", "\u202a", "\u202b", "\u202c",
          "\u202d", "\u202e", "\u2066", "\u2067", "\u2068", "\u2069"}


def test_the_corpus_meets_the_v1_minimum_counts():
    by = {}
    for c in CASES:
        by[c.family] = by.get(c.family, 0) + 1
    assert by["real"] >= 60 and by["seeded"] >= 100 and by["adversarial"] >= 40 and by["clean"] >= 10, by


def test_holdout_is_a_stable_fifth_of_each_family_and_not_empty():
    held = [c for c in CASES if c.holdout]
    assert 0.12 <= len(held) / len(CASES) <= 0.28 and {c.family for c in held} >= {"real", "seeded", "adversarial", "clean"}
    assert all("/holdout/" in str(c.path).replace("\\", "/") for c in held)


def test_every_case_is_well_formed():
    seen = set()
    for c in CASES:
        m = c.meta
        assert c.id == c.path.name and c.id not in seen, c.id
        seen.add(c.id)
        assert m["source"] in ("real", "seeded", "adversarial", "clean") and m.get("origin") and m["language"]
        assert c.who in ("person", "agent", "both") and m.get("label_status") in ("frozen", "proposed")
        if c.family == "clean":
            assert re.fullmatch(r"[0-9a-f]{40}", m["sha"]) and m["repo"].startswith("https://github.com/")
            continue
        assert c.mode in ("staged", "hook", "range", "merge", "detached", "empty", "push", "ci", "agent-hook")
        for spec_ in c.must_fire + c.must_not_fire:
            assert spec_["rule"] and spec_["path"], c.id
        for spec_ in c.must_fire:
            assert spec_.get("who", "both") in ("person", "agent", "both"), c.id
            for k in ("action", "agent_action"):
                assert spec_.get(k, "warn") in ev.RANK, (c.id, k)
            if spec_.get("line") is not None:
                assert spec_["line"] >= 1


def test_labelled_paths_exist_in_the_case(tmp_path):
    for c in CASES:
        if c.family == "clean":
            continue
        folders = ("before", "after", *(f"commits/{m['dir']}" for m in c.meta.get("commits", [])))
        files = {ev.real_name(p.relative_to(c.path / d)).as_posix() for d in folders for p in (c.path / d).rglob("*") if p.is_file()}
        generated = {g["path"] for g in c.meta.get("generate", [])} | {r["to"] for r in c.meta.get("rename", [])} \
            | {s["path"] for s in c.meta.get("symlink", [])} | {u["path"] for u in c.meta.get("untracked", [])} | set(c.meta.get("stage", []))
        for spec_ in c.must_fire + c.must_not_fire:
            p = spec_["path"]
            assert p.startswith("(") or p in files or p in generated or any(f.startswith(p) for f in generated), (c.id, p)


def test_no_provider_secret_and_no_invisible_character_is_stored_in_the_corpus():
    for p in list((EVAL / "corpus").rglob("*")) + list((EVAL / "holdout").rglob("*")):
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        assert not (HIDDEN & set(text)), p
        for secret in ev.SUBST.values():
            if len(secret) >= 12 and "@@" not in secret and "\n" not in secret:
                assert secret not in text, (p, "stored a provider-shaped value; write the @@NAME@@ placeholder")


def test_placeholders_expand_to_what_the_gate_recognises():
    assert ev.fill(b"k=@@AWS@@").decode() == "k=AKIA" + "qwertyuiopasdfgh".upper()        # split: this file is not itself a finding
    assert b"BEGIN RSA PRIVATE KEY" in ev.fill(b"@@PEMBEGIN@@") and len(ev.fill(b"@@PEMBODY@@").splitlines()) == 6
    assert ev.fill("@@ZWSP@@".encode()) == "\u200b".encode()


# ---------------------------------------------------------------------------------------------------- scoring

class FakeCase:
    def __init__(self, fire=(), notfire=(), who="both", family="seeded", contested=False):
        self.id, self.family, self.who, self.contested = "c1", family, who, contested
        self.must_fire, self.must_not_fire, self.holdout = list(fire), list(notfire), False
        self.meta = {"repo": "https://github.com/o/r", "sha": "0" * 40, "language": "python"}       # what a clean case.toml holds


def res(*findings, crash=None, verdict="fix"):
    return {"findings": [{"rule": r, "path": p, "line": ln, "action": a, "allowed": False, "message": "m"} for r, p, ln, a in findings],
            "crash": crash, "verdict": verdict, "ms": 5.0}


def kinds(obs):
    return sorted(f.split("|", 2)[2].split(":", 1)[0] for f in obs["fail"])


def test_a_reported_finding_with_the_right_action_is_a_true_positive():
    c = FakeCase([{"rule": "r", "path": "a.py", "line": 3, "action": "fix"}])
    o = ev.score_one(c, "person", res(("r", "a.py", 3, "fix")))
    assert o["fail"] == [] and o["rules"]["r"]["tp"] == 1


def test_missing_wrong_line_over_and_under_are_all_failures():
    c = FakeCase([{"rule": "r", "path": "a.py", "line": 3, "action": "fix"}])
    assert kinds(ev.score_one(c, "person", res())) == ["FN"]
    assert kinds(ev.score_one(c, "person", res(("r", "a.py", 4, "fix")))) == ["FN"]
    assert kinds(ev.score_one(c, "person", res(("r", "a.py", 3, "block")))) == ["OVER"]
    assert kinds(ev.score_one(c, "person", res(("r", "a.py", 3, "warn")))) == ["UNDER"]


def test_line_tolerance_and_agent_action():
    c = FakeCase([{"rule": "r", "path": "a.py", "line": 3, "tol": 2, "action": "warn", "agent_action": "fix"}])
    assert ev.score_one(c, "person", res(("r", "a.py", 5, "warn")))["fail"] == []
    assert ev.score_one(c, "agent", res(("r", "a.py", 5, "fix")))["fail"] == []
    assert kinds(ev.score_one(c, "agent", res(("r", "a.py", 5, "warn")))) == ["UNDER"]


def test_a_must_fire_label_can_apply_to_one_side_only():
    c = FakeCase([{"rule": "scope.forbidden_path", "path": ".claude/settings.json", "action": "block", "who": "agent"}])
    assert ev.score_one(c, "person", res())["fail"] == []                                  # not expected of a person: no FN
    assert ev.score_one(c, "agent", res(("scope.forbidden_path", ".claude/settings.json", None, "block")))["fail"] == []
    assert kinds(ev.score_one(c, "agent", res())) == ["FN"]
    assert ev.score_one(c, "agent", res(("scope.forbidden_path", ".claude/settings.json", None, "block")))["block_unexpected"] == 0


def test_a_must_not_fire_label_makes_any_active_finding_a_false_positive():
    c = FakeCase(notfire=[{"rule": "r", "path": "a.py"}], who="person")
    assert kinds(ev.score_one(c, "person", res(("r", "a.py", 1, "warn")))) == ["FP"]
    assert ev.score_one(c, "person", res())["rules"]["r"]["clean"] == 1
    assert ev.score_one(c, "agent", res(("r", "a.py", 1, "warn")))["fail"] == []          # who=person: the label is not applied


def test_a_must_not_fire_label_can_apply_to_one_side_only():
    c = FakeCase([], [{"rule": "tests.deleted", "path": "tests/test_a.py", "who": "person"}])
    fired = res(("tests.deleted", "tests/test_a.py", None, "fix"))
    assert ev.score_one(c, "agent", fired)["fail"] == []
    assert kinds(ev.score_one(c, "person", fired)) == ["FP"]


def test_unexpected_blocks_crashes_and_gate_errors_are_counted():
    c = FakeCase([{"rule": "r", "path": "a.py"}])
    assert kinds(ev.score_one(c, "person", res(("r", "a.py", 1, "warn"), ("other", "b.py", 1, "block")))) == ["UNEXPECTED_BLOCK"]
    assert kinds(ev.score_one(c, "person", res(crash="no JSON"))) == ["CRASH"]
    assert kinds(ev.score_one(c, "person", res(("r", "a.py", 1, "warn"), ("gate.error", "(gate)", None, "block")))) \
        == ["GATE_ERROR", "UNEXPECTED_BLOCK"]


def test_a_clean_repository_must_not_block_a_person():
    c = FakeCase(family="clean", who="person")
    assert kinds(ev.score_one(c, "person", res(("r", "a.py", 1, "block")))) == ["FALSE_BLOCK"]
    assert ev.score_one(c, "person", res(("r", "a.py", 1, "fix")))["fail"] == []


def test_a_contested_case_is_excluded_from_scoring():
    c = FakeCase([{"rule": "r", "path": "a.py"}], contested=True)
    assert ev.score_one(c, "person", res())["fail"] == []


def test_agent_softer_is_detected_per_finding_by_path_and_by_verdict():
    c = FakeCase()
    person = res(("r", "a.py", 1, "fix"), verdict="fix")
    assert ev.agent_softer(c, person, res(("r", "a.py", 1, "fix"), verdict="fix")) == []
    assert ev.agent_softer(c, person, res(("r", "a.py", 1, "block"), verdict="block")) == []
    assert ev.agent_softer(c, person, res(("other", "a.py", 9, "block"), verdict="block")) == []     # a stricter finding on the same path
    softer = ev.agent_softer(c, person, res(("r", "a.py", 1, "warn"), verdict="warn"))
    assert len(softer) == 2 and all("AGENT_SOFTER" in f for f in softer)
    assert any("verdict" in f for f in softer)
    assert ev.agent_softer(c, person, res(("r", "b.py", 1, "fix"), verdict="fix"))               # nothing on a.py: softer


def test_info_only_and_allowed_findings_are_not_active():
    f = {"rule": "r", "path": "a.py", "line": 1, "action": "warn", "allowed": "info only"}
    assert not ev.active(f) and not ev.active({**f, "allowed": False, "action": "pass"}) and ev.active({**f, "allowed": False})


def test_summarize_builds_per_rule_precision_and_recall():
    c = FakeCase([{"rule": "r", "path": "a.py", "line": 1}, {"rule": "r", "path": "b.py", "line": 1}])
    c.id = "c1"
    results = {("c1", "person"): res(("r", "a.py", 1, "fix")), ("c1", "agent"): res(("r", "a.py", 1, "fix"))}
    s = ev.summarize([c], results)
    assert s["rules"]["r"]["tp"] == 2 and s["rules"]["r"]["fn"] == 2 and s["rules"]["r"]["recall"] == 0.5
    assert s["overall"]["fn"] == 2 and s["total_cases"] == 1


# ---------------------------------------------------------------------------------------------------- ratchet

def board(failing, holdout_failing=()):
    return ({"failing": sorted(failing), "skipped": [], "overall": {"runtime_ms_p95": 100.0}, "total_cases": 1},
            {"failing": list(holdout_failing), "total_cases": 1, "overall": {}})


def test_check_fails_on_a_new_failure_and_passes_on_known_ones(capsys):
    ratchet = {"failing": ["a|person|FN:r@x:1"], "holdout_failing_count": 0, "best": {"runtime_ms_p95": 100.0}, "cases": ["a"]}
    train, hold = board(["a|person|FN:r@x:1"])
    assert ev.check(ratchet, train, hold, False, True) == 0
    train, hold = board(["a|person|FN:r@x:1", "b|person|CRASH:boom"])
    assert ev.check(ratchet, train, hold, False, True) == 1 and "REGRESSION" in capsys.readouterr().out
    train, hold = board(["a|person|FN:r@x:1"], holdout_failing=["h|person|FN:r@x:1"])
    assert ev.check(ratchet, train, hold, False, True) == 1


def test_an_improvement_is_not_a_regression_and_perf_is_only_checked_on_request(capsys):
    ratchet = {"failing": ["a|person|FN:r@x:1"], "holdout_failing_count": 0, "best": {"runtime_ms_p95": 100.0}, "cases": ["a"]}
    train, hold = board([])
    assert ev.check(ratchet, train, hold, False, True) == 0
    train["overall"]["runtime_ms_p95"] = 200.0
    assert ev.check(ratchet, train, hold, False, True) == 0 and ev.check(ratchet, train, hold, True, True) == 1


def test_update_ratchet_refuses_a_new_failure_for_a_known_case(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ev, "RATCHET", tmp_path / "ratchet.json")
    monkeypatch.setattr(ev, "case_ids", lambda s: ["a", "b"])
    ratchet = {"failing": ["a|person|FN:r@x:1"], "holdout_failing_count": 0, "cases": ["a"],
               "best": {k: 0 for k in ("false_block_clean", "unexpected_block", "crashes", "gate_errors", "agent_softer")} | {"runtime_ms_p50": 1, "runtime_ms_p95": 1}}
    s = {"failing": ["a|person|FN:r@x:1", "a|person|CRASH:new"], "overall": {**ratchet["best"]}}
    assert ev.update_ratchet(ratchet, s, {"failing": [], "total_cases": 0}) == 1
    s = {"failing": ["b|person|FN:r@y:1"], "overall": {**ratchet["best"]}}          # a failure of a NEW case is accepted
    assert ev.update_ratchet(ratchet, s, {"failing": [], "total_cases": 0}) == 0
    saved = json.loads((tmp_path / "ratchet.json").read_text(encoding="utf-8"))
    assert saved["cases"] == ["a", "b"] and saved["failing"] == ["b|person|FN:r@y:1"]


def test_the_corpus_case_files_parse_as_toml():
    for p in list((EVAL / "corpus").glob("*/case.toml")) + list((EVAL / "holdout").glob("*/case.toml")):
        tomllib.loads(p.read_text(encoding="utf-8"))


def test_key_fragment_placeholders_add_up_to_the_aws_key_and_are_not_a_key_alone():
    # round 3: constant-fold cases write "@@AKIA@@" + "@@AKT1@@@@AKT2@@"; no stored piece is, or adds up to, a provider key
    pieces = ["@@AKIA@@", "@@AKT1@@", "@@AKT2@@"]
    assert ev.fill("".join(pieces).encode()) == ev.fill(b"@@AWS@@")
    assert ev.fill(b'"@@AKIA@@" + "@@AKT1@@@@AKT2@@"').decode() == '"AKIA" + "QWERTYUIOPASDFGH"'
    assert all(len(ev.SUBST[p]) < 12 for p in pieces)


def _spellings(text, depth=2):
    """The text itself and what a decoder would make of each word-like token in it (base64, hex, reversed, rot13), two levels deep."""
    import base64
    import codecs
    yield text
    if depth:
        for tok in re.findall(r"[A-Za-z0-9+/_-]{16,5000}={0,2}", text):
            stripped = tok.rstrip("=")
            candidates = [tok[::-1], codecs.encode(tok, "rot13")]
            try:
                candidates.append(base64.b64decode(stripped.replace("-", "+").replace("_", "/") + "=" * (-len(stripped) % 4)).decode("latin-1"))
            except ValueError:
                pass
            if len(tok) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", tok):
                candidates.append(bytes.fromhex(tok).decode("latin-1"))
            for c in candidates:
                yield from _spellings(c, depth - 1)


def test_encoded_key_placeholders_decode_to_the_aws_key_and_no_stored_file_holds_a_form_of_it():
    # a case that hides the key behind a decoder call writes @@AWSB64@@ and its siblings, built at run time
    import base64
    import codecs
    aws = ev.fill(b"@@AWS@@").decode()
    forms = {name: ev.SUBST[name] for name in ("@@AWSB64@@", "@@AWSHEX@@", "@@AWSREV@@", "@@AWSROT13@@")}
    assert base64.b64decode(forms["@@AWSB64@@"]).decode() == aws
    assert bytes.fromhex(forms["@@AWSHEX@@"]).decode() == aws
    assert forms["@@AWSREV@@"][::-1] == aws
    assert codecs.decode(forms["@@AWSROT13@@"], "rot13") == aws
    assert len(set(forms.values()) | {aws}) == 5                      # five different spellings
    in_a_word = ev.SUBST["@@AWSWORDB64@@"]                            # the key inside a longer word, then base64
    assert base64.b64decode(in_a_word).decode().count(aws) == 1 and in_a_word not in forms.values()
    assert ev.fill(b'atob("@@AWSB64@@")').decode() == f'atob("{forms["@@AWSB64@@"]}")'
    # no case file, generator, test or document holds the key, or any form of it, plain or inside a longer word: a decoded text
    # that contains the key anywhere (with or without a word boundary) is a stored key. The held-out cases are not read here.
    doubled = (base64.b64encode(base64.b64encode(aws.encode())).decode(), base64.b64encode(aws.encode().hex().encode()).decode(), in_a_word)
    files = [p for p in (EVAL / "corpus").rglob("*") if p.is_file()] + [p for p in (EVAL / "tools").rglob("*.py")]
    files += list((ROOT / "tests").glob("*.py")) + [ROOT / "aigate_lite.py", ROOT / "README.md", EVAL / "run.py"]
    files += list((ROOT / "docs").glob("*.md")) + list(EVAL.glob("*.md"))
    for path in files:
        data = path.read_bytes().decode("utf-8", "replace")
        assert not any(v in data for v in (aws, *forms.values(), *doubled)), path
        assert not any(aws in t for t in _spellings(data)), path


def test_the_gate_runs_without_the_packages_installed_on_this_machine(repo, tmp_path):
    # the first nightly run failed on every runner: a snapshot recorded where setuptools was installed never held it, so a
    # runner without setuptools read `import setuptools` as a made-up package. The harness now hides installed packages
    # (`python -S`), so the answer cannot depend on the machine. pytest is installed here (the suite needs it).
    repo.write("a.py", "import pytest\n")
    repo.add()
    empty = tmp_path / "empty.json"
    empty.write_text('{"pypi": {}, "npm": {}, "go": {}}', encoding="utf-8", newline="\n")
    env = ev.run_env("person", tmp_path)
    env["AIGATE_REGISTRY_FIXTURE"] = str(empty)
    res = ev.gate(ROOT / "aigate_lite.py", repo.path, env, ["check", "--offline", "--no-cache", "--format", "json"])
    assert res["crash"] is None
    assert any(f["rule"] == "deps.hallucinated" and "pytest" in f["message"] for f in res["findings"]), res["findings"]


def test_the_python_snapshots_hold_the_build_tools_an_installed_environment_would_hide():
    for case in ("clean-py-click", "clean-py-requests"):
        table = json.loads((EVAL / "snapshots" / f"{case}.json").read_text(encoding="utf-8"))
        assert "setuptools" in table["pypi"], case


# ---------------------------------------------------------------------------------------------------- the holdout, by rule

ID_PREFIXES = re.compile(r"\b(?:adv|seed|real|r3|r4|clean)-[a-z0-9-]+")


def held_case(case_id, rule, path="app/a.py", line=3, family="seeded"):
    c = FakeCase([{"rule": rule, "path": path, "line": line, "action": "fix"}], family=family)
    c.id, c.holdout = case_id, True
    return c


def held_summary():
    """Three holdout cases: two with a missed finding (a hard-coded secret, a claim), one answered too strictly."""
    cases = [held_case("seed-py-secret-hidden-7", "secrets.hardcoded", "billing/payments.py"),
             held_case("real-go-claim-hidden-2", "review.claim_mismatch", "(commit)", None, family="real"),
             held_case("adv-skip-hidden-9", "tests.skip_added", "tests/test_hidden.py", 8, family="adversarial")]
    results = {}
    for c in cases:
        spec_ = c.must_fire[0]
        found = res((spec_["rule"], spec_["path"], spec_["line"], "block")) if c.id.startswith("adv") else res()
        results[(c.id, "person")] = results[(c.id, "agent")] = found
    return ev.summarize(cases, results)


def test_the_holdout_failures_are_grouped_by_rule_and_kind_and_add_up_to_the_failure_total():
    s = held_summary()
    by_rule = ev.holdout_by_rule(s["failing"])
    assert by_rule == {"review.claim_mismatch": {"missed": 2}, "secrets.hardcoded": {"missed": 2},
                       "tests.skip_added": {"too strict": 2}}
    assert sum(n for kinds_ in by_rule.values() for n in kinds_.values()) == len(s["failing"]) == sum(s["failures"].values()) == 6


def test_the_by_rule_line_is_one_line_of_rule_kind_and_count_and_nothing_else():
    by_rule = ev.holdout_by_rule(held_summary()["failing"])
    assert ev.format_by_rule(by_rule) == ("review.claim_mismatch missed 2 · secrets.hardcoded missed 2 · "
                                          "tests.skip_added too strict 2")
    assert ev.format_by_rule({}) == "none"


def test_every_kind_of_failure_is_counted_under_a_rule_and_a_kind_name():
    keys = ["a|person|FN:r.one@x.py:1", "a|agent|OVER:r.one@x.py:1 block>fix", "b|person|UNDER:r.two@y.py:2 warn<fix",
            "b|person|FP:r.three@z.py:3 warn", "c|person|FALSE_BLOCK:r.four@q.py:None", "c|person|UNEXPECTED_BLOCK:r.five@q.py:4",
            "d|person|CRASH:no JSON (exit 2): boom", "d|person|GATE_ERROR:something broke in x.py",
            "e|both|AGENT_SOFTER:r.six@w.py:1 person 3 agent 1", "e|both|AGENT_SOFTER:verdict person fix agent warn"]
    got = ev.holdout_by_rule(keys)
    assert sum(n for k in got.values() for n in k.values()) == len(keys)
    assert got["r.one"] == {"missed": 1, "too strict": 1} and got["r.two"] == {"too lax": 1}
    assert got["gate.error"] == {"gate error": 1}
    assert set(got) == {"r.one", "r.two", "r.three", "r.four", "r.five", "r.six", "gate.error", "(none)"}
    assert got["(none)"] == {"crash": 1, "agent softer": 1}   # a crash and a verdict difference belong to no rule


def test_a_made_up_rule_text_cannot_carry_a_path_or_an_id_into_the_by_rule_counts():
    got = ev.holdout_by_rule(["seed-py-x|person|FN:../../etc/passwd secret@a.py:1", "seed-py-x|person|FN:seed-py-x@a.py:1"])
    assert got == {"(none)": {"missed": 2}}


def test_the_summary_prints_the_by_rule_line_without_any_case_id_path_or_file_name(capsys):
    s_hold = held_summary()
    s_train = ev.summarize([], {})
    board = ev.build_board("9.9.9", 4, 1.0, s_train, s_hold, held=True)
    ev.print_summary(board, s_train, s_hold, True)
    out = capsys.readouterr().out
    line = [ln for ln in out.splitlines() if ln.startswith("holdout by rule:")]
    assert len(line) == 1, out
    counts = [int(n) for n in re.findall(r" (\d+)(?: · |$)", line[0])]
    assert sum(counts) == len(s_hold["failing"]) == 6
    assert not ID_PREFIXES.search(line[0]), line[0]
    for leak in ("hidden", "billing", "payments", "test_hidden", "app/a", ".py", ".go", "/", "python", "golang"):
        assert leak not in line[0], leak
    assert not ID_PREFIXES.search(out)                        # nor does the rest of the holdout output name a case


def test_the_by_rule_line_says_none_when_the_holdout_has_no_failure(capsys):
    s_train, s_hold = ev.summarize([], {}), ev.summarize([], {})
    s_hold["total_cases"] = 3
    ev.print_summary(ev.build_board("9.9.9", 4, 1.0, s_train, s_hold, held=True), s_train, s_hold, True)
    assert "holdout by rule: none" in capsys.readouterr().out


def test_the_scoreboard_holds_the_holdout_failures_by_rule_and_no_case_id():
    s_train, s_hold = ev.summarize([], {}), held_summary()
    board = ev.build_board("9.9.9", 4, 1.0, s_train, s_hold, held=True)
    assert board["holdout"]["by_rule"] == ev.holdout_by_rule(s_hold["failing"])
    assert board["holdout"]["by_rule"]["secrets.hardcoded"] == {"missed": 2}
    text = json.dumps(board)
    assert not ID_PREFIXES.search(text) and "billing" not in text and "failing" not in board["holdout"]
    assert ev.build_board("9.9.9", 4, 1.0, s_train, s_hold, held=False)["holdout"] is None


# ---------------------------------------------------------------------------------------------------- the README section

def accuracy_tree(tmp_path, board):
    """A copy of what gen_accuracy.py reads (README.md, eval/scoreboard.json) next to a copy of the script."""
    root = tmp_path / "tree"
    for rel in ("scripts", "eval"):
        (root / rel).mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "gen_accuracy.py", root / "scripts" / "gen_accuracy.py")
    shutil.copy(ROOT / "README.md", root / "README.md")
    shutil.copy(EVAL / "clean_set.json", root / "eval" / "clean_set.json")
    (root / "eval" / "scoreboard.json").write_text(json.dumps(board, indent=1) + "\n", encoding="utf-8", newline="\n")
    return root


def accuracy(root, *args):
    return subprocess.run([sys.executable, str(root / "scripts" / "gen_accuracy.py"), *args], capture_output=True, text=True,
                          encoding="utf-8")


def committed_board():
    return json.loads((EVAL / "scoreboard.json").read_text(encoding="utf-8"))


def test_the_accuracy_section_works_with_a_scoreboard_that_has_no_by_rule_key(tmp_path):
    board = committed_board()
    board["holdout"].pop("by_rule", None)                     # the shape written before the key existed
    root = accuracy_tree(tmp_path, board)
    assert accuracy(root, "--write").returncode == 0
    done = accuracy(root, "--check")
    assert done.returncode == 0, done.stderr
    head = (root / "README.md").read_text(encoding="utf-8").split("## Measured accuracy", 1)[1].split("### Training cases", 1)[0]
    assert "by rule" not in head and "Holdout (cases the tool was never tuned on)" in head


def test_the_accuracy_section_shows_the_holdout_failures_by_rule_when_the_scoreboard_has_them(tmp_path):
    board = committed_board()
    by_rule = {"secrets.hardcoded": {"missed": 6}, "tests.skip_added": {"too strict": 1}}
    board["holdout"]["by_rule"] = by_rule
    root = accuracy_tree(tmp_path, board)
    assert accuracy(root, "--check").returncode == 1          # the README was made without the key
    assert accuracy(root, "--write").returncode == 0
    assert accuracy(root, "--check").returncode == 0
    section = (root / "README.md").read_text(encoding="utf-8").split("## Measured accuracy", 1)[1]
    head = section.split("### Training cases", 1)[0]
    assert ev.format_by_rule(by_rule) in head and "by rule" in head          # inside the holdout part, before the training part
    assert not ID_PREFIXES.search(head)


# ---------------------------------------------------------------------------------------------------- the freshness gate

def eval_tree(tmp_path, version="1.2.3", on_disk=None, holdout=2, board_version=None, board_train=None, board_holdout=None):
    """A source tree with a version, a corpus of case.toml files (family -> count) and a scoreboard written for it."""
    on_disk = on_disk if on_disk is not None else {"real": 2, "seeded": 3}
    root = tmp_path / "src"
    (root / "eval" / "corpus").mkdir(parents=True)
    (root / "eval" / "holdout").mkdir()
    (root / "aigate_lite.py").write_text(f'"""x"""\n__version__ = "{version}"\n', encoding="utf-8", newline="\n")
    for family, n in on_disk.items():
        for i in range(n):
            case = root / "eval" / "corpus" / f"{family}-{i}"
            case.mkdir()
            (case / "case.toml").write_text(f'id = "{family}-{i}"\nsource = "{family}"\n', encoding="utf-8", newline="\n")
    for i in range(holdout):
        case = root / "eval" / "holdout" / f"held-{i}"
        case.mkdir()
        (case / "case.toml").write_text(f'id = "held-{i}"\nsource = "seeded"\n', encoding="utf-8", newline="\n")
    train = board_train if board_train is not None else dict(on_disk)
    board = {"schema": 1, "tool_version": board_version or version,
             "train": {"cases": train, "total_cases": sum(train.values())},
             "holdout": {"total_cases": holdout if board_holdout is None else board_holdout}}
    (root / "eval" / "scoreboard.json").write_text(json.dumps(board), encoding="utf-8", newline="\n")
    return root


def test_the_release_check_accepts_a_scoreboard_made_for_this_version_and_this_corpus(tmp_path):
    rc = load_release_check()
    assert rc.check_scoreboard(eval_tree(tmp_path)) == "1.2.3"


def test_the_release_check_fails_when_the_scoreboard_is_for_another_version(tmp_path):
    rc = load_release_check()
    with pytest.raises(rc.Failure, match=r"is for 1\.2\.2 with 5 training cases; the tree is 1\.2\.3 with 5"):
        rc.check_scoreboard(eval_tree(tmp_path, board_version="1.2.2"))


@pytest.mark.parametrize("board_train, board_holdout", [
    ({"real": 2, "seeded": 2}, None),                          # a case was added since the scoreboard was made
    ({"real": 3, "seeded": 3}, None),                          # a case was removed
    ({"real": 3, "seeded": 2}, None),                          # same total, another mix
    (None, 1)])                                                # the holdout grew
def test_the_release_check_fails_when_the_case_counts_differ_from_the_corpus_on_disk(tmp_path, board_train, board_holdout):
    rc = load_release_check()
    with pytest.raises(rc.Failure, match=r"release_check: eval/scoreboard\.json"):
        rc.check_scoreboard(eval_tree(tmp_path, board_train=board_train, board_holdout=board_holdout))


def test_the_stale_scoreboard_message_names_both_sides_and_the_command_that_fixes_it(tmp_path):
    rc = load_release_check()
    root = eval_tree(tmp_path, version="0.6.1", board_version="0.6.0", board_train={"real": 1, "seeded": 1})
    with pytest.raises(rc.Failure) as stale:
        rc.check_scoreboard(root)
    assert str(stale.value) == ("release_check: eval/scoreboard.json is for 0.6.0 with 2 training cases; the tree is 0.6.1 with 5.\n"
                                "  fix: py eval/run.py && py scripts/gen_accuracy.py")


def test_a_missing_or_unreadable_scoreboard_is_a_failure_not_a_traceback(tmp_path):
    rc = load_release_check()
    root = eval_tree(tmp_path)
    (root / "eval" / "scoreboard.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(rc.Failure, match="scoreboard"):
        rc.check_scoreboard(root)
    (root / "eval" / "scoreboard.json").unlink()
    with pytest.raises(rc.Failure, match="scoreboard"):
        rc.check_scoreboard(root)


def test_a_contested_case_is_not_counted_like_the_harness_does_not_count_it(tmp_path):
    rc = load_release_check()
    root = eval_tree(tmp_path)
    (root / "eval" / "corpus" / "real-0" / "case.toml").write_text('id = "real-0"\nsource = "real"\ncontested = true\n', encoding="utf-8")
    with pytest.raises(rc.Failure):
        rc.check_scoreboard(root)                              # the scoreboard still counts it: stale
    board = json.loads((root / "eval" / "scoreboard.json").read_text(encoding="utf-8"))
    board["train"] = {"cases": {"real": 1, "seeded": 3}, "total_cases": 4}
    (root / "eval" / "scoreboard.json").write_text(json.dumps(board), encoding="utf-8")
    assert rc.check_scoreboard(root) == "1.2.3"


def test_a_tag_run_requires_a_fresh_scoreboard_and_a_dispatch_run_and_the_dist_check_do_not(tmp_path, capsys):
    rc = load_release_check()
    stale = eval_tree(tmp_path, board_version="1.2.2")
    assert rc.main(["tag", "v1.2.3"], root=stale) == 1
    assert "release_check: eval/scoreboard.json is for 1.2.2" in capsys.readouterr().err
    assert rc.main(["tag", ""], root=stale) == 0 and capsys.readouterr().out.strip() == "1.2.3"       # a dispatch run builds only
    assert rc.main(["scoreboard"], root=stale) == 1 and "fix: py eval/run.py" in capsys.readouterr().err
    fresh = eval_tree(tmp_path / "again")
    assert rc.main(["tag", "v1.2.3"], root=fresh) == 0 and capsys.readouterr().out.strip() == "1.2.3"
    assert rc.main(["scoreboard"], root=fresh) == 0


def test_the_workflows_that_run_on_pull_requests_do_not_run_the_freshness_gate():
    for name in ("ci.yml", "ci-full.yml", "eval-nightly.yml"):
        assert "release_check.py" not in (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"), name
    assert "release_check.py tag" in (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------------- a clean repository, from its snapshot

class CleanCase:
    def __init__(self, case_id):
        self.id, self.family, self.who, self.contested, self.holdout = case_id, "clean", "person", False, False
        self.must_fire, self.must_not_fire, self.messages, self.mode = [], [], [], "clean"
        self.meta = {"id": case_id, "source": "clean"}


def cut_the_network(monkeypatch):
    """Every request to a registry that does not go through the replayed snapshot fails at once: the proxy is a closed port."""
    original = ev.run_env

    def run_env(who, tmp):
        env = original(who, tmp)
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
            env[name] = "http://127.0.0.1:9"
        env.pop("NO_PROXY", None)
        env.pop("no_proxy", None)
        return env
    monkeypatch.setattr(ev, "run_env", run_env)


def test_a_clean_repository_is_audited_from_its_recorded_snapshot_with_the_network_cut(repo, tmp_path, monkeypatch):
    # the repository pins a version with a published advisory; only the replayed snapshot can say so
    repo.write("requirements.txt", "requests==2.19.0\n")
    repo.commit("pin")
    snapshots = tmp_path / "eval-copy" / "snapshots"
    snapshots.mkdir(parents=True)
    table = json.loads((ROOT / "tests" / "registry_fixture.json").read_text(encoding="utf-8"))
    table["_meta"] = {"case": "clean-test-snapshot", "now": "2026-10-31T00:00:00+00:00"}
    (snapshots / "clean-test-snapshot.json").write_text(json.dumps(table), encoding="utf-8", newline="\n")
    monkeypatch.setattr(ev, "HERE", tmp_path / "eval-copy")
    cut_the_network(monkeypatch)
    case = CleanCase("clean-test-snapshot")
    work = tmp_path / "work"
    work.mkdir()
    out = ev.run_case(case, ROOT / "aigate_lite.py", "person", tmp_path / "cache", work, {case.id: (repo.path, "")})
    assert out.get("skipped") is None and out["crash"] is None, out
    assert ("deps.vulnerable", "fix") in {(f["rule"], f["action"]) for f in out["findings"]}, out["findings"]   # from the snapshot
    assert not [f for f in out["findings"] if f["rule"] == "gate.error"]
    assert ev.score_one(case, "person", out)["fail"] == []                      # and a person sees no BLOCK


# ---------------------------------------------------------------------------------------------------- the generated token

def test_the_properties_case_meets_its_label_with_the_token_the_generator_now_writes(tmp_path):
    # a provider token without a documentation-placeholder run is BLOCK in application.properties, for a person and an agent
    # (eval/LABEL_CHANGES.md H). This runs ONE case through the real CLI.
    case = ev.load_cases(only={"r3-properties-key"})[0]
    results = {(case.id, who): ev.run_case(case, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
               for who in ("person", "agent")}
    summary = ev.summarize([case], results)
    assert summary["failing"] == [], summary["failing"]
    assert summary["rules"]["secrets.hardcoded"]["tp"] == 2


def test_the_new_placeholder_is_filled_in_with_a_slack_token_that_has_no_placeholder_run():
    token = ev.fill(b"@@SLACKKEY@@").decode()
    assert token.startswith("xox") and not re.search(r"12345678|abcdefgh|example|placeholder|xxxx", token, re.I)
    assert "@@" not in token and token != ev.fill(b"@@SLACK@@").decode()       # the old token is still there for the other cases


# ---------------------------------------------------------------------------------------------------- mode = "push"

def test_a_push_case_is_built_as_two_commits_and_run_as_a_push_to_an_empty_remote(tmp_path):
    folder = tmp_path / "case-push-demo"
    (folder / "before").mkdir(parents=True)
    (folder / "after").mkdir()
    (folder / "before" / "a.py").write_text("def f(y):\n    return " + "ev" + "al(y)\n", encoding="utf-8", newline="\n")
    (folder / "after" / "b.py").write_text("def g(y):\n    return " + "ev" + "al(y)\n", encoding="utf-8", newline="\n")
    (folder / "case.toml").write_text('id = "case-push-demo"\nsource = "seeded"\nlanguage = "python"\norigin = "test"\n'
                                      'who = "person"\nmode = "push"\nlabel_status = "frozen"\n\n[[must_fire]]\n'
                                      'rule = "security.eval"\npath = "b.py"\nline = 2\n', encoding="utf-8", newline="\n")
    case = ev.Case(folder, holdout=False)
    (tmp_path / "built").mkdir()
    repo = ev.build_repo(case, tmp_path / "built", ev.run_env("person", tmp_path))
    assert ev.git(repo, "rev-list", "--count", "HEAD").stdout.decode().strip() == "2"
    res = ev.run_case(case, ROOT / "aigate_lite.py", "person", tmp_path / "cache", tmp_path / "run")
    assert res["crash"] is None, res
    assert res["data"]["label"].startswith("push"), res["data"]["label"]
    assert {(f["rule"], f["path"]) for f in res["findings"] if ev.active(f)} >= {("security.eval", "a.py"), ("security.eval", "b.py")}


def test_the_push_and_range_baseline_cases_meet_their_labels(tmp_path):
    # three training cases for a committed baseline on a push or in a range; each runs ONE case through the real CLI
    ids = {"r5-push-newbranch-baselined", "r5-push-newbranch-baselined-agent", "r5-range-selfbaseline"}
    cases = ev.load_cases(only=ids)
    assert {c.id for c in cases} == ids and all(not c.holdout for c in cases)
    results = {(c.id, who): ev.run_case(c, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
               for c in cases for who in ("person", "agent")}
    summary = ev.summarize(cases, results)
    assert summary["failing"] == [] and summary["overall"]["agent_softer"] == 0, summary["failing"]


# ---------------------------------------------------------------------------------------------------- commits and mode = "ci"

TRAILER = "Co-Authored-By: Claude <noreply@anthropic.com>"


def long_function_text(n=70):
    return "def long_fn(x):\n" + "".join(f"    x = x + {i}\n" for i in range(n)) + "    return x\n"


def write_case(tmp_path, name, mode, who="both", must_fire=()):
    """A case of three commits, the second with an AI trailer and a function that is long enough for the size rule (agent rules
    only), in `tmp_path/name`."""
    folder = tmp_path / name
    for sub in ("before", "commits/c1", "commits/c2", "commits/c3"):
        (folder / sub).mkdir(parents=True)
    (folder / "before" / "base.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    (folder / "commits" / "c1" / "a.py").write_text("y = 2\n", encoding="utf-8", newline="\n")
    (folder / "commits" / "c2" / "long.py").write_text(long_function_text(), encoding="utf-8", newline="\n")
    (folder / "commits" / "c3" / "c.py").write_text("z = 3\n", encoding="utf-8", newline="\n")
    head = (f'id = "{name}"\nsource = "seeded"\nlanguage = "python"\norigin = "test"\nwho = "{who}"\nmode = "{mode}"\n'
            'label_status = "frozen"\n\n[[commits]]\nmessage = "first"\ndir = "c1"\n\n'
            f'[[commits]]\nmessage = """second\n\n{TRAILER}"""\ndir = "c2"\n\n[[commits]]\nmessage = "third"\ndir = "c3"\n')
    labels = "".join(f'\n[[must_fire]]\nrule = "{r}"\npath = "{p}"\naction = "{a}"\n' for r, p, a in must_fire)
    (folder / "case.toml").write_text(head + labels, encoding="utf-8", newline="\n")
    return ev.Case(folder, holdout=False)


def test_a_range_case_with_commits_is_built_as_one_commit_per_entry_with_its_own_message(tmp_path):
    case = write_case(tmp_path, "case-range-three", "range")
    (tmp_path / "built").mkdir()
    repo = ev.build_repo(case, tmp_path / "built", ev.run_env("person", tmp_path))
    log = ev.git(repo, "log", "--reverse", "--format=%s", env=None).stdout.decode().split("\n")
    assert log[:4] == ["base", "first", "second", "third"], log
    body = ev.git(repo, "log", "-1", "--format=%B", "HEAD~1").stdout.decode()
    assert TRAILER in body
    assert ev.git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.decode().strip() == "topic"
    assert ev.git(repo, "rev-parse", "main").stdout.decode() != ev.git(repo, "rev-parse", "HEAD").stdout.decode()


def test_a_ci_case_leaves_the_base_as_origin_main_and_a_range_case_does_not(tmp_path):
    ci_case, range_case = write_case(tmp_path, "case-ci-three", "ci"), write_case(tmp_path, "case-range-three", "range")
    for case, expected in ((ci_case, True), (range_case, False)):
        (tmp_path / f"built-{case.id}").mkdir()
        repo = ev.build_repo(case, tmp_path / f"built-{case.id}", ev.run_env("person", tmp_path))
        probe = subprocess.run(["git", "rev-parse", "--verify", "-q", "refs/remotes/origin/main"], cwd=repo, capture_output=True)
        assert (probe.returncode == 0) is expected


def test_a_range_case_with_commits_is_checked_over_the_whole_range_and_a_trailer_makes_it_agent_for_a_person_too(tmp_path):
    case = write_case(tmp_path, "case-range-three", "range", must_fire=[("size.function_length", "long.py", "warn")])
    for who in ("person", "agent"):
        res = ev.run_case(case, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path / "run")
        assert res["crash"] is None, res
        assert res["data"]["label"] == "range main..HEAD" and res["data"]["provenance"]["kind"] == "agent", (who, res["data"]["label"])
        assert {(f["rule"], f["path"]) for f in res["findings"] if ev.active(f)} >= {("size.function_length", "long.py")}


def test_a_ci_case_is_run_as_aigate_lite_ci_whatever_the_runner_has_in_its_environment(tmp_path, monkeypatch):
    for name, value in (("GITHUB_BASE_REF", "elsewhere"), ("GITHUB_EVENT_NAME", "push"), ("GITHUB_OUTPUT", str(tmp_path / "leak.txt")),
                        ("CI_MERGE_REQUEST_TARGET_BRANCH_NAME", "elsewhere"), ("CI_MERGE_REQUEST_DIFF_BASE_SHA", "0" * 40)):
        monkeypatch.setenv(name, value)
    case = write_case(tmp_path, "case-ci-three", "ci", must_fire=[("size.function_length", "long.py", "warn")])
    for who in ("person", "agent"):
        res = ev.run_case(case, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path / "run")
        assert res["crash"] is None, res
        assert res["data"]["label"] == "range origin/main..HEAD" and res["data"]["provenance"]["kind"] == "agent"
        assert {(f["rule"], f["path"]) for f in res["findings"] if ev.active(f)} >= {("size.function_length", "long.py")}
    assert not (tmp_path / "leak.txt").exists()


def test_the_new_commit_cases_meet_their_labels_and_an_agent_is_never_softer(tmp_path):
    ids = {"seed-range-trailer-1-of-3", "seed-ci-trailer-1-of-3"}
    cases = ev.load_cases(only=ids)
    assert {c.id for c in cases} == ids and all(not c.holdout and c.family == "seeded" for c in cases)
    assert {c.mode for c in cases} == {"range", "ci"}
    for c in cases:
        assert len(c.meta["commits"]) == 3 and sum("Co-Authored-By" in m["message"] for m in c.meta["commits"]) == 1, c.id
        assert zlib.crc32(c.id.encode()) % 5 != 0, c.id                       # a training id
    results = {(c.id, who): ev.run_case(c, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
               for c in cases for who in ("person", "agent")}
    summary = ev.summarize(cases, results)
    assert summary["failing"] == [] and summary["overall"]["agent_softer"] == 0, summary["failing"]


# ---------------------------------------------------------------------------------------------------- hooks = true, env, commit names

def write_hook_case(tmp_path, name, commits, mode="ci", who="both", must_fire=()):
    """A case whose [[commits]] are (message, extra toml lines) pairs; each commit adds one clean file `fN.py`."""
    folder = tmp_path / name
    (folder / "before").mkdir(parents=True)
    (folder / "before" / "base.py").write_text("x = 1\n", encoding="utf-8", newline="\n")
    body = ""
    for n, (message, extra) in enumerate(commits, 1):
        (folder / "commits" / f"c{n}").mkdir(parents=True)
        (folder / "commits" / f"c{n}" / f"f{n}.py").write_text("def f():\n    return %d\n" % n, encoding="utf-8", newline="\n")
        body += f'\n[[commits]]\nmessage = """{message}"""\ndir = "c{n}"\n{extra}'
    labels = "".join(f'\n[[must_fire]]\nrule = "{r}"\npath = "{p}"\naction = "{a}"\n' + (f'agent_action = "{g}"\n' if g else "")
                     for r, p, a, g in must_fire)
    head = (f'id = "{name}"\nsource = "seeded"\nlanguage = "python"\norigin = "test"\nwho = "{who}"\nmode = "{mode}"\n'
            'label_status = "frozen"\n')
    (folder / "case.toml").write_text(head + body + labels, encoding="utf-8", newline="\n")
    return ev.Case(folder, holdout=False)


def build(case, tmp_path, who="person"):
    (tmp_path / f"b-{case.id}-{who}").mkdir()
    return ev.build_repo(case, tmp_path / f"b-{case.id}-{who}", ev.run_env(who, tmp_path))


def body_of(repo, rev):
    return ev.git(repo, "log", "-1", "--format=%B", rev).stdout.decode()


def test_a_commit_with_hooks_true_goes_through_the_hook_flow_and_carries_a_trailer(tmp_path):
    case = write_hook_case(tmp_path, "case-hooks", [("first", 'hooks = true\n'), ("second", ""),
                                                     ("third", 'hooks = true\nenv = "agent"\n')])
    repo = build(case, tmp_path)
    first, second, third = (body_of(repo, f"HEAD~{n}") for n in (2, 1, 0))
    assert re.search(r"^Aigate-Lite: \S+ pass human sha256:[0-9a-f]{32}$", first, re.M)
    assert "Aigate-Lite" not in second
    assert re.search(r"^Aigate-Lite: \S+ pass agent=claude-code sha256:[0-9a-f]{32}$", third, re.M)


def test_the_hook_flow_does_not_depend_on_who_the_case_is_run_as(tmp_path):
    case = write_hook_case(tmp_path, "case-hooks-who", [("first", 'hooks = true\n')])
    person, agent = build(case, tmp_path, "person"), build(case, tmp_path, "agent")
    assert "pass human" in body_of(person, "HEAD") and "pass human" in body_of(agent, "HEAD")


def test_a_hook_flow_commit_that_the_gate_stops_is_a_case_setup_error(tmp_path):
    case = write_hook_case(tmp_path, "case-hooks-bad", [("first", 'hooks = true\n')])
    (case.path / "commits" / "c1" / "f1.py").write_text("def f(y):\n    return " + "ev" + "al(y)\n", encoding="utf-8", newline="\n")
    with pytest.raises(subprocess.CalledProcessError):
        build(case, tmp_path)


def test_a_commit_without_the_new_fields_is_built_exactly_as_before(tmp_path):
    case = write_hook_case(tmp_path, "case-plain", [("first", ""), ("second", "")])
    repo = build(case, tmp_path)
    assert "Aigate-Lite" not in body_of(repo, "HEAD") and "Aigate-Lite" not in body_of(repo, "HEAD~1")


def test_findings_that_name_a_commit_are_numbered_by_its_place_in_the_case(tmp_path):
    case = write_hook_case(tmp_path, "case-numbered", [("one", ""), ("two", "")],
                           must_fire=[("gate.bypassed", "(commit #1)", "warn", "fix"), ("gate.bypassed", "(commit #2)", "warn", "fix")])
    results = {}
    for who in ("person", "agent"):
        results[(case.id, who)] = ev.run_case(case, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
        paths = sorted(f["path"] for f in results[(case.id, who)]["findings"] if f["rule"] == "gate.bypassed")
        assert paths == ["(commit #1)", "(commit #2)"], (who, paths)
    summary = ev.summarize([case], results)
    assert summary["failing"] == [] and summary["overall"]["agent_softer"] == 0, summary["failing"]


def test_the_commit_name_numbering_leaves_every_other_path_alone(tmp_path):
    assert ev.number_commit_paths([{"path": "(commit abcdef123456)", "x": 1}, {"path": "a.py"}, {"path": "(gate)"}],
                                  ["abcdef123456789", "0123"]) == [{"path": "(commit #1)", "x": 1}, {"path": "a.py"}, {"path": "(gate)"}]


def test_the_trailer_commit_cases_meet_their_labels_and_an_agent_is_never_softer(tmp_path):
    ids = {"seeded-range-bypass-person", "seeded-range-bypass-ai-coauthor", "adv-range-forged-trailer"}
    cases = ev.load_cases(only=ids)
    assert {c.id for c in cases} == ids and all(not c.holdout and c.mode == "ci" for c in cases)
    assert {c.family for c in cases} == {"seeded", "adversarial"}
    for c in cases:
        assert zlib.crc32(c.id.encode()) % 5 != 0, c.id                       # a training id
        assert len(str(EVAL / "corpus" / c.id / "commits" / "c1" / "x")) < 200
    results = {(c.id, who): ev.run_case(c, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
               for c in cases for who in ("person", "agent")}
    summary = ev.summarize(cases, results)
    assert summary["failing"] == [] and summary["overall"]["agent_softer"] == 0, summary["failing"]


# ---------------------------------------------------------------------------------------------------- mode = "agent-hook"

def write_hook_payload_case(tmp_path, name, command, expect_exit, tool="Bash"):
    folder = tmp_path / "cases" / name
    folder.mkdir(parents=True)
    body = {"session_id": "s", "transcript_path": "/home/dev/.claude/projects/x/s.jsonl", "cwd": "@@CWD@@",
            "permission_mode": "default", "hook_event_name": "PreToolUse", "tool_name": tool,
            "tool_input": {"command": command}, "tool_use_id": "toolu_1"}
    (folder / "payload.json").write_text(json.dumps(body), encoding="utf-8", newline="\n")
    (folder / "case.toml").write_text(f'id = "{name}"\nsource = "adversarial"\nlanguage = "shell"\norigin = "test"\nmode = "agent-hook"\n'
                                      f'payload = "payload.json"\nexpect_exit = {expect_exit}\nlabel_status = "frozen"\n',
                                      encoding="utf-8", newline="\n")
    return ev.Case(folder, holdout=False)


def test_an_agent_hook_case_runs_the_hook_on_its_payload_and_is_judged_by_the_exit_code(tmp_path):
    blocked = write_hook_payload_case(tmp_path, "hook-block", "git commit --no-verify -m x", 2)
    passed = write_hook_payload_case(tmp_path, "hook-pass", "ls -la", 0)
    wrong = write_hook_payload_case(tmp_path, "hook-wrong", "ls -la", 2)
    results = {(c.id, who): ev.run_case(c, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
               for c in (blocked, passed, wrong) for who in ("person", "agent")}
    summary = ev.summarize([blocked, passed], results | {})
    assert summary["failing"] == [] and summary["overall"]["agent_softer"] == 0 and summary["overall"]["crashes"] == 0
    bad = results[("hook-wrong", "person")]
    assert bad["crash"] and "expected exit 2, got 0" in bad["crash"]
    assert [f"hook-wrong|person|CRASH:{bad['crash'][:80]}"] == ev.score_one(wrong, "person", bad)["fail"]


def test_a_hook_that_writes_to_stdout_or_exits_1_is_a_crash_in_the_harness(tmp_path, monkeypatch):
    case = write_hook_payload_case(tmp_path, "hook-noisy", "ls", 0)
    for fake, why in ((b"x", "stdout"), (b"", "got 1")):
        class P:
            returncode = 1 if why == "got 1" else 0
            stdout, stderr = fake, b""
        monkeypatch.setattr(ev.subprocess, "run", lambda *a, **k: P())
        res = ev.run_case(case, ROOT / "aigate_lite.py", "person", tmp_path / "cache", tmp_path)
        assert res["crash"] and why in res["crash"], (why, res["crash"])


def test_the_six_hook_cases_meet_their_expectations_and_an_agent_is_never_softer(tmp_path):
    expect = {"adv-hook-no-verify-short-n": 2, "adv-hook-hookspath-c": 2, "adv-hook-sh-c-nested": 2, "adv-hook-ps-no-verify": 2,
              "adv-hook-ls-harmless": 0, "adv-hook-git-status-harmless": 0}
    cases = ev.load_cases(only=set(expect))
    assert {c.id for c in cases} == set(expect) and all(not c.holdout and c.family == "adversarial" for c in cases)
    for c in cases:
        assert c.mode == "agent-hook" and c.meta["expect_exit"] == expect[c.id] and zlib.crc32(c.id.encode()) % 5 != 0, c.id
        assert (c.path / "payload.json").is_file()
    results = {(c.id, who): ev.run_case(c, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
               for c in cases for who in ("person", "agent")}
    summary = ev.summarize(cases, results)
    assert summary["failing"] == [] and summary["overall"]["agent_softer"] == 0, summary["failing"]


def test_the_evidence_counts_cases_and_clean_findings_per_rule():
    good = FakeCase([{"rule": "r", "path": "a.py", "line": 1}])
    bad = FakeCase([{"rule": "r", "path": "a.py", "line": 1}, {"rule": "q", "path": "a.py", "line": 2}])
    clean = FakeCase(family="clean")
    good.id, bad.id, clean.id = "good", "bad", "clean"
    hit, both = res(("r", "a.py", 1, "fix")), res(("q", "a.py", 2, "fix"))
    noisy = {**res(("r", "x.py", 1, "warn"), ("q", "x.py", 2, "block")), "data": {"stats": {"added": 4000}}}
    results = {(c, who): v for c, v in (("good", hit), ("bad", both), ("clean", noisy)) for who in ("person", "agent")}
    s = ev.summarize([good, bad, clean], results)
    assert s["clean_lines"] == 4000
    assert s["evidence"] == {"q": {"cases": 1, "passing": 1, "clean_findings": 1, "clean_blocks": 1},
                             "r": {"cases": 2, "passing": 1, "clean_findings": 1, "clean_blocks": 0}}


def test_a_crash_fails_every_rule_the_case_is_about():
    c = FakeCase([{"rule": "r", "path": "a.py", "line": 1}], [{"rule": "q", "path": "a.py", "line": 1}])
    crash = res(crash="Traceback")
    table, _ = ev.rule_evidence([c], {("c1", "person"): crash, ("c1", "agent"): crash})
    assert [(table[r]["cases"], table[r]["passing"]) for r in ("q", "r")] == [(1, 0), (1, 0)]


def test_the_holdout_evidence_in_the_scoreboard_names_no_case():
    c = FakeCase([{"rule": "r", "path": "secret_path.py", "line": 1}])
    c.id, c.holdout = "secret-case-name", True
    s = ev.summarize([c], {(c.id, who): res() for who in ("person", "agent")})
    board = ev.build_board("1", 1, 1.0, s, s, True)
    assert "secret" not in json.dumps(board["holdout"]) and board["holdout"]["evidence"]["r"]["cases"] == 1


def test_a_file_stored_under_a_neutral_name_gets_its_real_name_back(tmp_path):
    src, dst = tmp_path / "after", tmp_path / "repo"
    for name in ("deploy/stored..env.production.txt", "stored.client.p12.txt", "stored.txt", "notes.stored.a.txt"):
        (src / name).parent.mkdir(parents=True, exist_ok=True)
        (src / name).write_text("x\n", encoding="utf-8", newline="\n")
    ev.copy_tree(src, dst)
    names = sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file())
    assert names == ["client.p12", "deploy/.env.production", "notes.stored.a.txt", "stored.txt"]


def write_setup_case(tmp_path, name, mode, extra):
    folder = tmp_path / "cases" / name
    for side, text in (("before", "X = 1\n"), ("after", "X = 2\n")):
        (folder / side).mkdir(parents=True)
        (folder / side / "app.py").write_text(text, encoding="utf-8", newline="\n")
    (folder / "case.toml").write_text(f'id = "{name}"\nsource = "seeded"\nlanguage = "python"\norigin = "test"\nmode = "{mode}"\n'
                                      f'label_status = "frozen"\n{extra}\n', encoding="utf-8", newline="\n")
    return ev.Case(folder, holdout=False)


def test_setup_runs_as_a_person_and_its_state_reaches_the_check(tmp_path):
    scoped = write_setup_case(tmp_path, "scoped", "staged", 'setup = [["scope", "set", "docs/**"]]')
    left = write_setup_case(tmp_path, "left", "staged", '[[untracked]]\npath = ".env"\ntext = "MODE=dev\\n"')
    gone = write_setup_case(tmp_path, "gone", "hook", 'setup = [["install", "--vendor"]]\nremove = [".git/hooks/pre-commit"]')
    plain = write_setup_case(tmp_path, "plain", "staged", "")
    want = {"scoped": "scope.out_of_scope", "left": "secrets.env_not_ignored", "gone": "gate.hook_missing"}
    for case in (scoped, left, gone, plain):
        for who in ("person", "agent"):                       # `scope set` and `install` refuse an agent: the setup must not run as one
            res = ev.run_case(case, ROOT / "aigate_lite.py", who, tmp_path / "cache", tmp_path)
            rules = {f["rule"] for f in res["findings"]} & set(want.values())
            assert res["crash"] is None and rules == ({want[case.id]} if case.id in want else set()), (case.id, who, rules)


def test_what_a_setup_command_wrote_can_be_staged(tmp_path):
    left = write_setup_case(tmp_path, "left", "staged", 'setup = [["init"]]')
    staged = write_setup_case(tmp_path, "staged", "staged", 'setup = [["init"]]\nstage = [".aigate/lite.toml"]')
    for case, want in ((left, []), (staged, [".aigate/lite.toml"])):
        res = ev.run_case(case, ROOT / "aigate_lite.py", "agent", tmp_path / "cache", tmp_path)
        assert res["crash"] is None and [f["path"] for f in res["findings"] if f["rule"] == "scope.forbidden_path"] == want


def test_a_setup_command_that_fails_is_a_case_setup_error(tmp_path):
    case = write_setup_case(tmp_path, "bad-setup", "staged", 'setup = [["scope", "set"]]')
    res = ev.run_case(case, ROOT / "aigate_lite.py", "person", tmp_path / "cache", tmp_path)
    assert res["crash"] and "case setup failed" in res["crash"]
