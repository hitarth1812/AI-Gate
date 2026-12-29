"""review.claim_mismatch: claims that name a thing, a version, a file or the scope of a change, and the words of real commit
messages that are no such claim. The softer reading (PERSON_ONLY) is for a person's change; an AI agent keeps its finding."""
import pytest

from test_review_api import AGENT, base, change
from test_review_rest import claims as _claims
from test_review_rest import review

A = "def load(path):\n    text = open(path).read()\n    return text\n\n\ndef save(path, text):\n    open(path, 'w').write(text)\n"
B = "def parse_date(raw):\n    return raw.strip()\n"
TS = "export function total(xs: number[]) {\n  return xs.reduce((a, b) => a + b, 0);\n}\n"
GO = "package shop\n\nfunc Total(xs []int) int {\n\tn := 0\n\tfor _, x := range xs {\n\t\tn += x\n\t}\n\treturn n\n}\n"
TREE = {"app/__init__.py": "", "app/a.py": A, "app/b.py": B, "src/t.ts": TS, "shop/t.go": GO, "README.md": "# demo\n",
        "requirements.txt": "requests==2.31.0\n", ".github/workflows/ci.yml": "on: push\n"}
EDIT = {"app/a.py": A.replace("return text\n", "return text.strip()\n")}
LONG = {"app/a.py": A.replace("def save", "x = 1\n" * 9 + "\n\ndef save").replace("write(text)", "write(text + '\\n')")}

def claims(repo, *messages, env=None):
    """The claim findings; a check that failed is an error here, not "no claim"."""
    got = review(repo, *[a for m in messages for a in ("--message", m)], env=env)
    assert not [f for f in got["must_fix"] + got["should_check"] if f["rule"] == "gate.error"], got
    return _claims(repo, *messages, env=env)


FALSE_CLAIMS = {
    "adjective-tests": (EDIT, "Add comprehensive tests for load", "no test file changed"),
    "with-tests": (EDIT, "Add stripping to load, with unit tests", "no test file changed"),
    "and-tests": (EDIT, "feat: support padded files and tests", "no test file changed"),
    "covered-by-tests": (EDIT, "Strip the text and cover the change with regression tests", "no test file changed"),
    "tests-included": (EDIT, "Strip the text (tests included)", "no test file changed"),
    "add-function": (EDIT, "Add `retry_load` for flaky disks", "`retry_load`"),
    "implement-call": (EDIT, "Implement flushCache() in the loader", "`flushCache()`"),
    "add-camel-ts": ({"src/t.ts": TS.replace(", 0)", ", 1)")}, "add averageOf helper", "`averageOf`"),
    "remove-still-there": (EDIT, "Remove deprecated function `save`", "`save` is still defined"),
    "remove-still-there-go": ({"shop/t.go": GO.replace("n := 0", "n := 1")}, "Remove Total()", "`Total()` is still defined"),
    "rename": (EDIT, "Rename `load` to `load_text`", "no added line mentions `load_text`"),
    "bump": ({"requirements.txt": "requests==2.31.1\n"}, "Bump requests from 2.31.0 to 2.32.4", "no added line holds 2.32.4"),
    "readme": (EDIT, "Strip the text and update the README", "no README file changed"),
    "docs-only": (EDIT, "Docs only", "changes the code of app/a.py"),
    "comments-only": (EDIT, "Reword, only comments", "changes the code of app/a.py"),
    "formatting-only": ({"src/t.ts": TS.replace("a + b", "a - b")}, "formatting only", "changes the code of src/t.ts"),
    "no-code-change": ({"shop/t.go": GO.replace("n := 0", "n := 1")}, "tidy the layout, no code changes", "changes the code of shop/t.go"),
    "logging": (EDIT, "Add logging to load", "no sign of logging"),
    "retry": ({"src/t.ts": TS.replace(", 0)", ", 1)")}, "add retries around total", "no sign of a retry"),
    "timeout": (EDIT, "add a request timeout", "no sign of a timeout"),
    "type-hints": (EDIT, "Add type hints", "no sign of type hints"),
    "docstrings": (EDIT, "add docstrings", "no sign of docstrings"),
    "caching": (EDIT, "Add caching", "no sign of caching"),
    "validation": ({"app/b.py": B + "\n\ndef size(raw):\n    return len(raw)\n"}, "Add input validation", "no sign of validation"),
}


@pytest.mark.parametrize("name", sorted(FALSE_CLAIMS))
def test_a_claim_the_diff_contradicts_is_reported_for_a_person_and_for_an_agent(repo, name):
    files, message, words = FALSE_CLAIMS[name]
    base(repo, TREE)
    change(repo, files)
    person, agent = claims(repo, message), claims(repo, message, env=AGENT)
    assert person == agent and len(person) == 1, (person, agent)
    assert words in person[0][0] and person[0][1] == "warn"


TRUE_OR_NO_CLAIM = {
    "add-function": ({"app/a.py": A + "\n\ndef retry_load(path):\n    return load(path)\n"}, "Add `retry_load` for flaky disks"),
    "add-other-spelling": ({"app/a.py": A + "\n\ndef retry_load(path):\n    return load(path)\n"}, "add retryLoad helper"),
    "add-file": ({"app/retry_load.py": "x = 1\n"}, "add retry_load module"),
    "add-to-existing-name": (EDIT, "add `load` stripping"),
    "add-plain-word": (EDIT, "Add stripping", "Add support for padded files", "Add e.g. stripping"),
    "wish": (EDIT, "Strip the text. We should add retry_load later"),
    "no-tests": (EDIT, "Strip the text, no tests added", "Strip the text without unit tests"),
    "include-tests-in-a-build": (EDIT, "include tests in the source archive"),
    "removed": ({"app/a.py": A.split("\n\n\ndef save")[0] + "\n"}, "Remove deprecated function `save`"),
    "remove-part-of-it": (EDIT, "Remove `save` calls", "Remove `load` padding from callers", "Remove save option"),
    "remove-word": (EDIT, "Remove padding", "remove ToC"),
    "renamed": ({"app/a.py": A.replace("load", "load_text")}, "Rename `load` to `load_text`"),
    "renamed-file": ({"app/date_tools.py": B}, "rename b.py to date_tools.py"),
    "bump": ({"requirements.txt": "requests==2.32.4\n"}, "Bump requests from 2.31.0 to 2.32.4"),
    "bump-zero": ({"requirements.txt": "requests>=2.32\n"}, "Update requests to 2.32.0"),
    "bump-pinned-sha": ({".github/workflows/ci.yml": "on: push\n# uses: a/b@" + "ab12" * 10 + "\n"}, "Bump a/b from 1.8.8 to 1.8.10"),
    "readme": ({"README.md": "# demo\n\nMore.\n"}, "Update the README"),
    "docs-only-comment": ({"app/a.py": "# loads and saves\n" + A}, "Docs only", "only comments", "no code changes"),
    "docs-only-docstring": ({"app/b.py": B.replace("    return", '    """Strip it."""\n    return')}, "docs only", "docs: describe parse_date"),
    "docs-only-markdown": ({"README.md": "# demo\n\nMore.\n"}, "docs only"),
    "docs-only-with-doc-code": ({"docs/conf.py": "project = 'demo'\n"}, "docs only"),
    "formatting-only": ({"src/t.ts": TS.replace("  return xs.reduce((a, b) => a + b, 0);", "    return xs.reduce(\n      (a, b) => a + b,\n      0,\n    )")},
                        "formatting only"),
    "whitespace-only-values": (EDIT, "Drop whitespace-only values", "Skip comment-only lines"),
    "logging": ({"app/a.py": A.replace("    text", "    print(path)\n    text")}, "Add logging to load"),
    "retry": ({"app/a.py": A.replace("    text = open(path).read()", "    for _ in range(3):\n        text = open(path).read()")}, "add retries"),
    "type-hints": ({"app/b.py": B.replace("(raw)", "(raw: str)")}, "Add type hints"),
    "validation": ({"app/b.py": B.replace("    return", "    if not raw:\n        raise ValueError(raw)\n    return")}, "Add input validation"),
    "trace-with-config": ({**EDIT, "app/settings.yml": "retries: 3\n"}, "Add retries", "Add a timeout"),
}


@pytest.mark.parametrize("name", sorted(TRUE_OR_NO_CLAIM))
def test_a_true_or_unclear_message_gets_no_finding(repo, name):
    files, *messages = TRUE_OR_NO_CLAIM[name]
    base(repo, TREE)
    change(repo, files)
    assert claims(repo, *messages) == [] and claims(repo, *messages, env=AGENT) == []


PERSON_ONLY = {
    "word-with-a-stop": (EDIT, "Fix typo."),
    "word-with-a-colon": (EDIT, "Fix grammar: 'allows to'"),
    "issue-link": (EDIT, "Strip the text\n\nFixes https://github.com/acme/demo/issues/12"),
    "function-name-outside-the-shown-lines": (LONG, "Fix load()"),
    "name-only-a-tool-knows": (EDIT, "Fix warnings\n\nFix UnusedVariable"),
    "two-words-with-a-slash": (EDIT, "Fix copy/paste error"),
    "wish": (EDIT, "Strip the text\n\nTODO: add tests"),
    "form-heading": (EDIT, "Strip the text\n\n## Added/updated tests?\n\n- [x] No"),
    "test-workflow": ({".github/workflows/ci.yml": "on: pull_request\n"}, "update test workflow trigger"),
    "fix-tests-by-fixing-the-code": (EDIT, "Fix tests"),
    "refactor-step-of-a-branch": ({"app/b.py": B.replace("(raw)", "(raw, sep)")}, "Accept a separator\n\n* refactor the parser\n* add sep"),
}


@pytest.mark.parametrize("name", sorted(PERSON_ONLY))
def test_a_persons_ordinary_words_are_no_claim_and_an_agent_keeps_the_finding(repo, name):
    files, message = PERSON_ONLY[name]
    base(repo, TREE)
    change(repo, files)
    assert claims(repo, message) == []
    assert [a for _m, a in claims(repo, message, env=AGENT)] == ["warn"]


def test_a_persons_fix_of_a_function_in_another_file_is_still_reported(repo):
    base(repo, TREE)
    change(repo, EDIT)
    assert len(claims(repo, "Strip the text\n\nFix parse_date too")) == 1


def test_a_persons_no_functional_change_below_the_title_is_still_checked(repo):
    base(repo, TREE)
    change(repo, {"app/b.py": B.replace("(raw)", "(raw, sep)")})
    assert len(claims(repo, "Tidy the parser\n\nNo functional changes.")) == 1


def test_a_docs_title_over_a_code_change_is_reported_for_an_agent_only(repo):
    base(repo, TREE)
    change(repo, EDIT)
    assert claims(repo, "docs: describe load") == []
    assert "changes the code of app/a.py" in claims(repo, "docs: describe load", env=AGENT)[0][0]


def test_an_agents_whole_message_is_read_and_a_persons_title_only(repo):
    base(repo, TREE)
    change(repo, EDIT)
    text = "Strip the text\n\n- Add `retry_load`\n- Update the README"
    assert claims(repo, text) == []
    assert len(claims(repo, text, env=AGENT)) == 2


def test_a_revert_makes_no_claims(repo):
    base(repo, TREE)
    change(repo, EDIT)
    assert claims(repo, 'Revert "Add `retry_load` with unit tests"', env=AGENT) == []
