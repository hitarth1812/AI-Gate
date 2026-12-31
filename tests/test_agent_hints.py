"""An AI agent is never told to use AIGATE_ALLOW: the variable is ignored for it, so the hint would send it round in circles. A person's text
is unchanged."""
import json

import pytest

from conftest import aigate
from test_agent_format import result
from test_test_moves import PY, TREE, cut
from test_review_api import AGENT

ASSERTIONS = "Restore them. If the behaviour change is intended, stop and ask the human."
DELETED = "Restore it. If it was renamed or moved on purpose, stop and ask the human."
RENDER = {
    "text": lambda r: aigate.render_text(r),
    "text-verbose": lambda r: aigate.render_text(r, verbose=True),
    "agent": lambda r: aigate.render_agent(r),
    "agent-protocol-0": lambda r: aigate.render_agent(r, protocol=0),
    "json": lambda r: aigate.report_json(r),
    "sarif": lambda r: aigate.report_sarif(r),
    "github": lambda r: aigate.report_github(r),
    "review-text": lambda r: aigate.render_review_text(aigate.review_report(r)),
    "review-md": lambda r: aigate.render_review_md(aigate.review_report(r)),
    "review-json": lambda r: json.dumps(aigate.review_report(r)),
}


def one_of(rule, who, action):
    found = [aigate.make(rule, "tests/test_a.py", 3, "a message", key="k")]
    found[0].action = action
    res = result(found, action, 50)
    res.provenance = (who, "test")
    return res


def shown(fmt, res, capsys):
    capsys.readouterr()
    text = RENDER[fmt](res)
    return "\n".join(text) if isinstance(text, list) else (text or "") + capsys.readouterr().out


@pytest.mark.parametrize("fmt", sorted(RENDER))
def test_no_rule_shows_an_agent_the_variable_that_is_ignored_for_it(fmt, capsys):
    bad = [(rule, action) for rule in aigate.RULES for action in ("warn", "fix", "block")
           if "AIGATE_ALLOW" in shown(fmt, one_of(rule, "agent", action), capsys)]
    assert bad == []


@pytest.mark.parametrize("fmt", sorted(set(RENDER) - {"github"}))                # the github format prints no hint
def test_an_agent_is_told_what_to_do_instead_and_a_person_reads_what_it_always_did(fmt, capsys):
    for rule, text in (("tests.assertions_removed", ASSERTIONS), ("tests.deleted", DELETED)):
        agent, person = (" ".join(shown(fmt, one_of(rule, who, "fix"), capsys).split()) for who in ("agent", "human"))
        assert text in agent, (rule, agent)
        assert f"AIGATE_ALLOW={rule} git commit" in person and text not in person


def test_the_same_through_the_command_line(repo):
    for rel, text in TREE.items():
        repo.write(rel, text)
    repo.commit("base")
    repo.write("tests/test_calc.py", cut(PY, "def test_add_zero", "def test_add_negative").replace("    assert got == 3\n", ""))
    repo.add()
    for fmt in ("text", "agent", "json", "sarif", "github"):
        agent = repo.run("check", "--offline", "--format", fmt, env=AGENT).stdout
        assert "tests.deleted" in agent and "tests.assertions_removed" in agent and "AIGATE_ALLOW" not in agent, fmt
    person = repo.run("check", "--offline").stdout
    assert "AIGATE_ALLOW=tests.deleted git commit ..." in person
