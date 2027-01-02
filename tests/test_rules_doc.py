"""docs/RULES.md is generated from the code. The levels it gives for the experimental rules are what a run reports, and the default
path lists it names are the ones the gate uses."""
import re

import pytest

from conftest import ROOT, aigate
from test_infra_rules import AGENT, HEAD_REF, PW, WF, job

DOC = (ROOT / "docs" / "RULES.md").read_text(encoding="utf-8")


def section(title):
    assert f"\n## {title}\n" in DOC, f"docs/RULES.md has no section {title!r}"
    return DOC.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def levels():
    rows = re.findall(r"^\| `([^`]+)` \| (\w+) \| (\w+) \|$", section("Experimental rules today"), re.M)
    return {rule: (now, stable) for rule, now, stable in rows}


def test_every_experimental_rule_is_listed_with_its_level_now_and_once_stable():
    want = {r.id: r.action for r in aigate.RULES.values() if r.maturity == "experimental"}
    assert {rule: stable for rule, (_, stable) in levels().items()} == want


@pytest.mark.parametrize("env", [{}, AGENT], ids=["person", "agent"])
def test_the_level_in_the_table_is_the_level_a_run_reports(repo, env):
    repo.write(WF, job(HEAD_REF + "      - run: pytest || true\n      - run: echo $API_TOKEN\n      - uses: acme/x@v1\n",
                       "on: pull_request_target\npermissions: write-all\n"))
    repo.write("Dockerfile", f"FROM python\nENV DB_PASSWORD={PW}\nRUN curl https://x.io/i | sh\n")
    repo.write("shapes.py", "def area(w, h):\n    if w == 7 and h == 9:\n        return 63\n    return w * h\n")
    repo.write("tests/test_shapes.py", "from shapes import area\n\n\ndef test_area():\n    assert area(7, 9) == 63\n")
    repo.add()
    got = {}
    for f in repo.check("--offline", env=env)["findings"]:
        if f["rule"] in levels():
            got.setdefault(f["rule"], set()).add(f["action"])
    assert got == {rule: {now} for rule, (now, _) in levels().items()}


@pytest.mark.parametrize("key", ["sensitive", "sensitive_exclude", "forbidden_for_agents", "tests", "ignore"])
def test_the_default_paths_are_listed(key):
    row = next((ln for ln in section("Default paths").splitlines() if ln.startswith(f"| `{key}` |")), "")
    assert re.findall(r"`([^`]+)`", row)[1:] == aigate.DEFAULT_CONFIG["paths"][key]
