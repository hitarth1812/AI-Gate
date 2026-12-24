"""docs/SECURITY-MODEL.md promises nothing without a test: every claim names one, and every named test exists."""
import re

from conftest import ROOT

DOC = (ROOT / "docs" / "SECURITY-MODEL.md").read_text(encoding="utf-8")
CITED = re.compile(r"`(test_\w+\.py)::(test_\w+)`")


def test_every_named_test_exists():
    cited = set(CITED.findall(DOC))
    assert len(cited) >= 30
    missing = [f"{f}::{t}" for f, t in sorted(cited)
               if not (ROOT / "tests" / f).is_file() or not re.search(rf"^def {t}\(", (ROOT / "tests" / f).read_text(encoding="utf-8"), re.M)]
    assert missing == []


def test_every_claim_and_every_past_fix_names_a_test():
    column = None
    for line in DOC.splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")] if line.startswith("|") else None
        if cells is None:
            column = None
        elif cells[-1] == "Test":
            column = len(cells) - 1
        elif column is not None and not set(cells[-1]) <= set("-"):
            assert CITED.fullmatch(cells[column]), line


def test_the_model_says_what_it_does_not_promise():
    assert "## What it does not do" in DOC and "not a sandbox" in DOC


def test_the_policy_links_to_the_model():
    assert "docs/SECURITY-MODEL.md" in (ROOT / "SECURITY.md").read_text(encoding="utf-8")
