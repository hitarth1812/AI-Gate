#!/usr/bin/env python3
"""Does the evidence support the maturity of every rule? Reads the rule table, eval/scoreboard.json and eval/rule_maturity.json.

    python scripts/rule_maturity.py            # the evidence table, as Markdown
    python scripts/rule_maturity.py --check    # exit 1 when a stable rule lacks evidence and a written reason

A rule may be stable when all of this holds:
  * at least 20 true positives in the training cases, with a precision of 1.0 there;
  * no BLOCK, and at most 1 finding per 1,000 lines, on the clean repositories;
  * it was experimental in at least one released version;
  * at least 5 holdout cases name it, and at least 80% of them pass.
A stable rule that misses one needs a sentence under "exemptions" that says why. The script only proposes: changing a rule's
maturity is a one-line edit of the rule table that the maintainer makes.
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_TP, MAX_PER_1000, MIN_HOLDOUT, MIN_PASSING = 20, 1.0, 5, 0.8


def load_rules() -> dict:
    spec = importlib.util.spec_from_file_location("aigate_lite", ROOT / "aigate_lite.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("aigate_lite", mod)
    spec.loader.exec_module(mod)
    return mod.RULES


def collect(rules, board, data) -> dict:
    """{rule: evidence}. A value the scoreboard does not have yet is None and counts as missing."""
    train, hold = board["train"], board.get("holdout") or {}
    lines = train.get("clean_lines")
    out = {}
    for rid in rules:
        row = train["rules"].get(rid, {})
        clean = (train.get("evidence") or {}).get(rid, {})
        held = (hold.get("evidence") or {}).get(rid, {})
        out[rid] = {"tp": row.get("tp", 0), "fp": row.get("fp", 0), "over": row.get("over", 0), "precision": row.get("precision"),
                    "clean_blocks": clean.get("clean_blocks", 0) if lines else None,
                    "clean_per_1000": round(1000 * clean.get("clean_findings", 0) / lines, 3) if lines else None,
                    "holdout_cases": held.get("cases", 0), "holdout_passing": held.get("passing", 0),
                    "released": rid in data["stable_in_0_9"] or bool(data["experimental_since"].get(rid))}
    return out


def gaps(e) -> list:
    """What is missing before the rule may be stable, in words; an empty list when nothing is."""
    out = []
    if e["tp"] < MIN_TP:
        out.append(f"{e['tp']} of {MIN_TP} true positives")
    if e["precision"] != 1.0:
        out.append(f"precision {'not measured' if e['precision'] is None else e['precision']}")
    if e["clean_blocks"]:
        out.append(f"{e['clean_blocks']} BLOCK on clean repositories")
    if e["clean_per_1000"] is None:
        out.append("findings per 1,000 lines not measured")
    elif e["clean_per_1000"] > MAX_PER_1000:
        out.append(f"{e['clean_per_1000']} findings per 1,000 lines")
    if not e["released"]:
        out.append("not in a released version yet")
    if e["holdout_cases"] < MIN_HOLDOUT:
        out.append(f"{e['holdout_cases']} of {MIN_HOLDOUT} holdout cases")
    elif e["holdout_passing"] < MIN_PASSING * e["holdout_cases"]:
        out.append(f"{e['holdout_passing']} of {e['holdout_cases']} holdout cases pass")
    return out


def report(rules, evidence, exemptions) -> int:
    """The --check run: prints problems and promotion candidates; 1 when there is a problem."""
    problems = [f"{rid}: an exemption for a rule that does not exist" for rid in sorted(set(exemptions) - set(rules))]
    candidates = []
    for rid, rule in rules.items():
        missing = gaps(evidence[rid])
        if rule.maturity == "experimental":
            if rid in exemptions:
                problems.append(f"{rid}: experimental, so it needs no exemption")
            if not missing:
                candidates.append(rid)
        elif missing and not str(exemptions.get(rid, "")).strip():
            problems.append(f"{rid}: stable without evidence or a written reason ({'; '.join(missing)})")
    for line in problems:
        print("problem: " + line)
    for rid in candidates:
        print(f"promotion candidate: {rid} meets every criterion")
    kinds = [r.maturity for r in rules.values()]
    print(f"rule maturity: {kinds.count('stable')} stable, {kinds.count('experimental')} experimental, "
          f"{sum(1 for r in rules if r in exemptions)} with a written exemption, {len(problems)} problem{'' if len(problems) == 1 else 's'}")
    return 1 if problems else 0


def table(rules, evidence, exemptions) -> str:
    show = lambda v: "-" if v is None else str(v)                     # noqa: E731
    out = ["| rule | default | maturity | true positives | precision | clean BLOCK | per 1,000 lines | holdout passing | missing | exempt |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for rid, rule in sorted(rules.items()):
        e = evidence[rid]
        out.append(f"| `{rid}` | {rule.action} | {rule.maturity} | {e['tp']} | {show(e['precision'])} | {show(e['clean_blocks'])} | "
                   f"{show(e['clean_per_1000'])} | {e['holdout_passing']}/{e['holdout_cases']} | {'; '.join(gaps(e)) or 'nothing'} | "
                   f"{'yes' if rid in exemptions else 'no'} |")
    return "\n".join(out)


def main(argv) -> int:
    rules = load_rules()
    board = json.loads((ROOT / "eval" / "scoreboard.json").read_text(encoding="utf-8"))
    data = json.loads((ROOT / "eval" / "rule_maturity.json").read_text(encoding="utf-8"))
    evidence = collect(rules, board, data)
    if "--check" in argv:
        return report(rules, evidence, data["exemptions"])
    print(table(rules, evidence, data["exemptions"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
