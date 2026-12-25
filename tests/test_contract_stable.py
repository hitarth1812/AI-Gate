"""The stability promise of docs/CONTRACT.md: JSON keys, exit codes, rule ids and configuration keys."""
import json

from conftest import ROOT, aigate

TOP = {"tool", "version", "schema", "schema_version", "author", "url", "label", "tool_info", "provenance", "config", "verdict",
       "escalated", "risk", "exit_code", "stats", "notes", "not_scanned", "findings"}
FINDING = {"rule", "action", "severity", "confidence", "path", "line", "message", "hint", "fingerprint", "legacy_fingerprint",
           "sensitive_path", "allowed", "maturity"}


def staged(repo, text, path="src/a.py"):
    repo.write(path, text)
    repo.add()


def test_the_json_keys_of_schema_1(repo):
    staged(repo, "def f(x):\n    return eval(x)\n")
    doc = json.loads(repo.run("check", "--offline", "--format", "json").stdout)
    assert TOP <= set(doc) and doc["schema_version"] == 1
    assert all(FINDING <= set(f) for f in doc["findings"]) and doc["findings"]


def test_the_exit_code_of_every_verdict(repo):
    cases = {"pass": ("x = 1\n", 0), "warn": ("def f(x=[]):\n    return x\n", 0), "fix": ("def f(x):\n    return eval(x)\n", 1),
             "block": ("KEY = '" + "AKIA" + "qwertyuiopasdfgh".upper() + "'\n", 1)}
    for verdict, (text, code) in cases.items():
        staged(repo, text)
        proc = repo.run("check", "--offline", "--format", "json")
        assert (json.loads(proc.stdout)["verdict"], proc.returncode) == (verdict, code)
    assert repo.run("check", "--no-such-flag").returncode == 2


def test_no_rule_id_of_0_9_disappears_without_a_tombstone():
    released = json.loads((ROOT / "eval" / "rule_maturity.json").read_text(encoding="utf-8"))["stable_in_0_9"]
    assert [r for r in released if r not in aigate.RULES and r not in aigate.RULE_TOMBSTONES] == []
    assert not set(aigate.RULE_TOMBSTONES) & set(aigate.RULES)                  # an id is never reused


def test_a_removed_rule_id_is_answered_with_what_happened_to_it(monkeypatch, capsys):
    monkeypatch.setitem(aigate.RULE_TOMBSTONES, "old.rule", "removed in 1.2; use code.todo")
    problems = []
    cfg = aigate.merge_config({"rules": {"old.rule": "fix"}, "allow": [{"rule": "old.rule", "reason": "r"}]}, problems)
    aigate.validate_config(cfg, problems)
    assert len(problems) == 2 and all("removed in 1.2; use code.todo" in p for p in problems)
    assert cfg["rules"] == {} and cfg["allow"] == []
    assert aigate.main(["explain", "old.rule"]) == 0
    assert "removed in 1.2" in capsys.readouterr().out


def test_a_deprecated_key_still_works_and_is_reported(monkeypatch):
    monkeypatch.setitem(aigate.DEPRECATED_KEYS, "gate.old_offline", ("gate.offline", "1.1"))
    monkeypatch.setitem(aigate.DEPRECATED_KEYS, "gate.old_gone", (None, "1.1"))
    problems = []
    cfg = aigate.merge_config({"gate": {"old_offline": "block", "old_gone": 3}}, problems)
    assert cfg["gate"]["offline"] == "block" and "old_offline" not in cfg["gate"] and "old_gone" not in cfg["gate"]
    assert len(problems) == 2 and all("deprecated since 1.1" in p for p in problems) and "gate.offline" in problems[0]
    problems = []                                                        # the new name wins when both are set, in either order
    cfg = aigate.merge_config({"gate": {"offline": "skip", "old_offline": "block"}}, problems)
    assert cfg["gate"]["offline"] == "skip" and len(problems) == 1


def test_a_deprecated_key_is_not_undone_by_a_preset(monkeypatch):
    monkeypatch.setitem(aigate.DEPRECATED_KEYS, "gate.old_offline", ("gate.offline", "1.1"))
    problems = []
    raw = aigate.apply_preset({"preset": "strict", "gate": {"old_offline": "skip"}}, problems)
    assert aigate.merge_config(raw, problems)["gate"]["offline"] == "skip"


def test_the_document_says_what_is_and_is_not_promised():
    text = (ROOT / "docs" / "CONTRACT.md").read_text(encoding="utf-8")
    for phrase in ("Status: stable", "two minor", "never reused", "What is not covered", "Rule maturity", "experimental"):
        assert phrase in text, phrase
