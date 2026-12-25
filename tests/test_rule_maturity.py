"""Rule maturity: an experimental rule can never stop a person with a BLOCK, whatever the config, the path or the risk score
says, and an AI agent's result is never softer than a person's."""
import dataclasses
import importlib.util
import json

import pytest

from conftest import ROOT, aigate
from maturity_helpers import check_experimental, run_experimental

RULE = "security.eval"
RANK = {"off": 0, "pass": 0, "warn": 1, "fix": 2, "block": 3}


def eval_change(repo, path="auth/login.py", copies=1):
    for n in range(copies):
        repo.write(path.replace(".py", f"{n or ''}.py"), f"def run_{n}(text):\n    return eval(text)\n")
    repo.add()


def config(repo, text):
    repo.write(".aigate/lite.toml", text)
    repo.commit("config")


def of(doc, rule=RULE):
    return [f for f in doc["findings"] if f["rule"] == rule and not f["allowed"]]


def test_every_rule_has_a_known_maturity_and_no_released_rule_was_downgraded():
    assert {r.maturity for r in aigate.RULES.values()} <= {"stable", "experimental"}
    released = json.loads((ROOT / "eval" / "rule_maturity.json").read_text(encoding="utf-8"))["stable_in_0_9"]
    assert len(released) == 81
    assert [r for r in released if aigate.RULES[r].maturity != "stable"] == []


def test_a_sensitive_path_does_not_make_an_experimental_rule_block_a_person(repo):
    eval_change(repo)
    assert [f["action"] for f in repo.check()["findings"] if f["rule"] == RULE] == ["block"]       # stable: auth/ escalates it
    doc = check_experimental(repo, [RULE])
    assert [f["action"] for f in of(doc)] == ["fix"] and doc["verdict"] == "fix"


def test_a_config_that_says_block_gives_fix_and_says_so(repo):
    config(repo, f'version = 1\n[rules]\n"{RULE}" = "block"\n')
    eval_change(repo, "src/run.py")
    doc = check_experimental(repo, [RULE])
    assert [f["action"] for f in of(doc)] == ["fix"] and doc["verdict"] == "fix"
    assert any(RULE in note and "experimental" in note for note in doc["notes"]), doc["notes"]
    agent = check_experimental(repo, [RULE], agent=True)
    assert [f["action"] for f in of(agent)] == ["block"]


def test_the_risk_score_of_experimental_findings_alone_never_blocks_a_person(repo):
    eval_change(repo, "src/run.py", copies=14)
    stable = repo.check()
    assert stable["verdict"] == "block" and stable["escalated"]
    doc = check_experimental(repo, [RULE])
    assert doc["verdict"] == "fix" and not doc["escalated"]
    assert 0 < doc["risk"] <= stable["risk"]
    assert check_experimental(repo, [RULE], agent=True)["verdict"] in ("fix", "block")


def test_an_experimental_finding_counts_half_in_the_risk_score(repo):
    eval_change(repo, "src/run.py")
    full, half = repo.check()["risk"], check_experimental(repo, [RULE])["risk"]
    assert full > 0 and abs(half - full / 2) <= 0.1


def test_experimental_false_hides_the_findings_from_a_person_and_not_from_an_agent(repo):
    config(repo, "version = 1\n[gate]\nexperimental = false\n")
    eval_change(repo, "src/run.py")
    assert of(check_experimental(repo, [RULE])) == []
    assert [f["action"] for f in of(check_experimental(repo, [RULE], agent=True))] == ["fix"]
    assert [f["action"] for f in of(repo.check())] == ["fix"]                    # a stable rule is not touched by the switch


def test_a_bad_value_of_the_switch_is_reported_and_keeps_the_rules_on(repo):
    config(repo, '[gate]\nexperimental = "no"\n')
    eval_change(repo, "src/run.py")
    doc = check_experimental(repo, [RULE])
    assert of(doc) and any("gate.experimental" in f["message"] for f in doc["findings"] if f["rule"] == "gate.config_invalid")


def test_turning_one_experimental_rule_off_still_works(repo):
    config(repo, f'[rules]\n"{RULE}" = "off"\n')
    eval_change(repo, "src/run.py")
    assert of(check_experimental(repo, [RULE])) == []


class Ctx:
    """What apply_policy reads, for one path."""
    strict, baseline, cache = False, set(), {}

    def __init__(self, agent, cfg, sensitive):
        self.agent, self.cfg, self._sensitive, self.cache = agent, cfg, sensitive, {"generated": {}}

    def sensitive(self, path):
        return self._sensitive

    escalates_for_person = sensitive

    def text(self, spec):
        return None


@pytest.mark.parametrize("maturity", ["stable", "experimental"])
def test_an_agent_is_never_softer_than_a_person_for_any_rule(monkeypatch, maturity):
    monkeypatch.setattr(aigate, "is_generated", lambda ctx, path: False)
    worse = []
    for rid, rule in list(aigate.RULES.items()):
        monkeypatch.setitem(aigate.RULES, rid, dataclasses.replace(rule, maturity=maturity))
        for override in (None, "off", "warn", "fix", "block"):
            for human in (None, "pass", "warn", "fix"):
                for sensitive in (False, True):
                    level = {}
                    for agent in (False, True):
                        cfg = json.loads(json.dumps(aigate.DEFAULT_CONFIG))
                        cfg["rules"] = {rid: override} if override else {}
                        f = aigate.make(rid, "auth/x.py", 1, "m")
                        if human and RANK[human] > RANK[f.action]:
                            continue                                       # `human` is only ever a softer action
                        f.human = human
                        got = aigate.apply_policy([f], Ctx(agent, cfg, sensitive), {})
                        level[agent] = RANK[got[0].action] if got else 0
                    if level and level[True] < level[False]:
                        worse.append((rid, override, human, sensitive, level))
                    if maturity == "experimental" and level.get(False, 0) > RANK["fix"]:
                        worse.append((rid, "blocks a person", override, human, sensitive))
    assert worse == []


def test_text_json_and_explain_show_the_maturity(repo):
    eval_change(repo, "src/run.py")
    text = run_experimental(repo, [RULE], "check", "--staged", "--offline")
    assert "[experimental]" in text.stdout
    assert "[experimental]" not in repo.run("check", "--staged", "--offline").stdout
    assert [f["maturity"] for f in of(check_experimental(repo, [RULE]))] == ["experimental"]
    assert [f["maturity"] for f in of(repo.check())] == ["stable"]
    assert "maturity: experimental" in run_experimental(repo, [RULE], "explain", RULE).stdout
    assert "maturity: stable" in repo.run("explain", RULE).stdout


def test_rules_md_has_a_maturity_column():
    text = (ROOT / "docs" / "RULES.md").read_text(encoding="utf-8")
    assert "| rule | default | severity | maturity | what |" in text
    for rule in aigate.RULES.values():
        assert f"| `{rule.id}` | {rule.action} | {rule.severity} | {rule.maturity} |" in text


# ------------------------------------------------------------------------------------------------ the evidence script

def load_script():
    spec = importlib.util.spec_from_file_location("rule_maturity", ROOT / "scripts" / "rule_maturity.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GOOD = {"tp": 24, "fp": 0, "over": 0, "precision": 1.0, "clean_blocks": 0, "clean_per_1000": 0.2, "holdout_cases": 6,
        "holdout_passing": 5, "released": True}


def test_a_rule_that_meets_every_criterion_has_no_gap():
    assert load_script().gaps(GOOD) == []


@pytest.mark.parametrize("change, word", [
    ({"tp": 19}, "true positives"), ({"precision": 0.96}, "precision"), ({"precision": None}, "precision"),
    ({"clean_blocks": 1}, "clean"), ({"clean_per_1000": 1.01}, "1,000 lines"), ({"clean_per_1000": None}, "1,000 lines"),
    ({"released": False}, "released"), ({"holdout_cases": 4, "holdout_passing": 4}, "holdout"), ({"holdout_passing": 4}, "holdout")])
def test_each_missing_criterion_is_named(change, word):
    found = load_script().gaps({**GOOD, **change})
    assert len(found) == 1 and word in found[0], found


def test_check_fails_for_a_stable_rule_without_evidence_or_a_written_reason(capsys):
    mod = load_script()
    rules = {"a.good": aigate.Rule("a.good", "fix", "low", 1.0, "t", "h"), "a.thin": aigate.Rule("a.thin", "fix", "low", 1.0, "t", "h"),
             "a.new": aigate.Rule("a.new", "fix", "low", 1.0, "t", "h", False, "experimental")}
    evidence = {"a.good": GOOD, "a.thin": {**GOOD, "tp": 2}, "a.new": GOOD}
    assert mod.report(rules, evidence, {}) == 1
    out = capsys.readouterr().out
    assert "a.thin" in out and "promotion candidate: a.new" in out
    assert mod.report(rules, evidence, {"a.thin": "kept stable: shipped before the maturity system"}) == 0
    assert mod.report(rules, evidence, {"a.thin": "  "}) == 1


def test_an_exemption_for_a_rule_that_does_not_need_or_have_one_is_an_error(capsys):
    mod = load_script()
    rules = {"a.new": aigate.Rule("a.new", "fix", "low", 1.0, "t", "h", False, "experimental")}
    assert mod.report(rules, {"a.new": GOOD}, {"a.new": "why"}) == 1
    assert mod.report(rules, {"a.new": GOOD}, {"a.gone": "why"}) == 1
    assert "a.gone" in capsys.readouterr().out


def test_the_repository_passes_its_own_check():
    assert load_script().main(["--check"]) == 0
