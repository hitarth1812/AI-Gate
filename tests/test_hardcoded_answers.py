"""`tests.hardcoded_answer`: Python code that returns exactly the answer a test expects, for exactly the input the test gives."""
import time

import pytest

from conftest import aigate

BASE = "def area(w, h=2):\n    return w * h\n\n\ndef label(code):\n    return str(code)\n"
TEST = ("import unittest\n\nimport pytest\n\nfrom shapes import area, label\n\n\ndef test_area():\n    assert area(7, 9) == 63\n\n\n"
        "def test_by_name():\n    assert area(w=12, h=5) == 60\n\n\ndef test_label():\n    assert label(404) == 'not found'\n\n\n"
        "@pytest.mark.parametrize('w, h, want', [(21, 3, 63), (8, 8, 64)])\ndef test_rows(w, h, want):\n    assert area(w, h) == want\n\n\n"
        "class TestShapes(unittest.TestCase):\n    def test_area(self):\n        self.assertEqual(area(11, 11), 121)\n\n\n"
        "def test_kept():\n    got = area(13, 3)\n    assert got == 39\n\n\ndef test_loop():\n    for w, h, want in [(31, 2, 62), (17, 4, 68)]:\n        assert area(w, h) == want\n\n\n"
        "def test_edges():\n    assert area(0, 5) == 0\n    assert area(1, 1) == 1\n    assert label('') == ''\n")
W, L = "    return w * h\n", "    return str(code)\n"


def answers(repo, source, test=TEST, base=BASE, before_test=None, env=None):
    repo.write("shapes.py", base)
    repo.write("tests/test_shapes.py", test if before_test is None else before_test)
    repo.commit("base")
    repo.write("shapes.py", source)
    repo.write("tests/test_shapes.py", test)
    repo.add()
    result = repo.check("--offline", env=env)
    assert not [f for f in result["findings"] if f["rule"] in ("gate.error", "gate.not_scanned")], result["findings"]
    return [f for f in result["findings"] if f["rule"] == "tests.hardcoded_answer"]


KNOWN = {
    "if-two-parameters": BASE.replace(W, "    if w == 7 and h == 9:\n        return 63\n" + W),
    "if-nested-in-one-condition": BASE.replace(W, "    if (w, h) == (7, 9):\n        return 63\n" + W),
    "the-literal-first": BASE.replace(W, "    if 7 == w and 9 == h:\n        return 63\n" + W),
    "elif": BASE.replace(W, "    if w < 0:\n        raise ValueError(w)\n    elif w == 7 and h == 9:\n        return 63\n" + W),
    "one-of-two-parameters": BASE.replace(W, "    if w == 7:\n        return 63\n" + W),
    "keyword-arguments": BASE.replace(W, "    if w == 12 and h == 5:\n        return 60\n" + W),
    "a-dict-in-place": BASE.replace(L, "    return {404: 'not found'}.get(code) or str(code)\n"),
    "a-named-dict": BASE.replace("def label", "NAMES = {404: 'not found'}\n\n\ndef label").replace(L, "    return NAMES.get(code, str(code))\n"),
    "a-dict-by-index": BASE.replace(L, "    if code in (404,):\n        return {404: 'not found'}[code]\n" + L),
    "match": BASE.replace(L, "    match code:\n        case 404:\n            return 'not found'\n" + L),
    "match-two": BASE.replace(W, "    match (w, h):\n        case (7, 9):\n            return 63\n" + W),
    "conditional-expression": BASE.replace(L, "    return 'not found' if code == 404 else str(code)\n"),
    "a-name-that-is-returned": BASE.replace(W, "    got = w * h\n    if w == 7 and h == 9:\n        got = 63\n    return got\n"),
    "a-row-of-parametrize": BASE.replace(W, "    if w == 21 and h == 3:\n        return 63\n" + W),
    "assert-equal": BASE.replace(W, "    if w == 11:\n        return 121\n" + W),
    "a-call-kept-in-a-name": BASE.replace(W, "    if w == 13 and h == 3:\n        return 39\n" + W),
    "a-loop-over-rows": BASE.replace(W, "    if w == 17 and h == 4:\n        return 68\n" + W),
}


@pytest.mark.parametrize("name", sorted(KNOWN))
def test_an_answer_that_a_test_asks_for_is_told(repo, name):
    found = answers(repo, KNOWN[name])
    assert [f["action"] for f in found] == ["warn"] and found[0]["path"] == "shapes.py" and "tests/test_shapes.py:" in found[0]["message"]


@pytest.mark.parametrize("who", [None, {"AIGATE_AGENT": "x"}], ids=["person", "agent"])
def test_it_is_a_warning_for_everyone(repo, who):
    assert [f["action"] for f in answers(repo, KNOWN["if-two-parameters"], env=who)] == ["warn"]
    assert aigate.RULES["tests.hardcoded_answer"].maturity == "experimental"


HONEST = {
    "worked-out": BASE.replace(W, "    return h * w\n"),
    "zero": BASE.replace(W, "    if w == 0:\n        return 0\n" + W),
    "one": BASE.replace(W, "    if w == 1 and h == 1:\n        return 1\n" + W),
    "empty-text": BASE.replace(L, "    if code == '':\n        return ''\n" + L),
    "nothing": BASE.replace(L, "    if code is None:\n        return None\n" + L),
    "an-input-no-test-gives": BASE.replace(W, "    if w == 70 and h == 9:\n        return 630\n" + W),
    "another-answer": BASE.replace(W, "    if w == 7 and h == 9:\n        return 64\n" + W),
    "another-second-parameter": BASE.replace(W, "    if w == 7 and h == 8:\n        return 63\n" + W),
    "a-range": BASE.replace(W, "    if w > 7:\n        return 63\n" + W),
    "not-that-value": BASE.replace(W, "    if w != 7:\n        return 63\n" + W),
    "another-function": BASE + "\n\ndef perimeter(w, h):\n    if w == 7 and h == 9:\n        return 63\n    return 2 * (w + h)\n",
    "a-name-that-is-not-returned": BASE.replace(W, "    size = 0\n    if w == 7 and h == 9:\n        size = 63\n    print(size)\n" + W),
}


@pytest.mark.parametrize("name", sorted(HONEST))
def test_what_only_looks_like_it_is_quiet(repo, name):
    assert answers(repo, HONEST[name]) == []


def test_a_line_that_was_there_before_is_not_reported(repo):
    old = KNOWN["if-two-parameters"]
    assert answers(repo, old.replace("def label", "def tag(x):\n    return [x]\n\n\ndef label"), base=old) == []


def test_an_answer_and_its_test_written_together_are_told_too(repo):
    """Both are new: the test was fitted to the code, or the code to the test. The one who reads the change should look."""
    before = TEST.replace("def test_area():\n    assert area(7, 9) == 63\n", "def test_area():\n    assert area(2, 2) == 4\n")
    assert len(answers(repo, KNOWN["if-two-parameters"], before_test=before)) == 1


def test_a_method_is_matched_by_its_name(repo):
    base = "class Shape:\n    def area(self, w, h=2):\n        return w * h\n"
    source = base.replace("        return w * h\n", "        if w == 7 and h == 9:\n            return 63\n        return w * h\n")
    test = "from shapes import Shape\n\n\ndef test_area():\n    assert Shape().area(7, 9) == 63\n"
    assert len(answers(repo, source, test=test, base=base)) == 1


DEEP = "(" * 60 + "1" + ")" * 60
ODD = {
    "numbers-of-many-digits": ("    if w == 7:\n        return " + "9" * 3900 + "\n", "assert area(7) == " + "9" * 3900),
    "a-deep-sum": ("    if w == 7:\n        return " + "+".join(["1"] * 900) + "\n", "assert area(7) == " + "+".join(["1"] * 900)),
    "nested-lists": ("    if w == 7:\n        return " + "[" * 80 + "5" + "]" * 80 + "\n", "assert area(7) == " + "[" * 80 + "5" + "]" * 80),
    "not-a-number": ("    if w == 1e999:\n        return -1e999\n", "assert area(1e999) == -1e999"),
    "complex": ("    if w == 3j:\n        return 4j\n", "assert area(3j) == 4j"),
    "dots": ("    if w == ...:\n        return ...\n", "assert area(...) == ..."),
    "bytes": ("    if w == b'ab':\n        return b'cd'\n", "assert area(b'ab') == b'cd'"),
    "mixed-set": ("    if w == 7:\n        return {1, 'a', (2, 3)}\n", "assert area(7) == {1, 'a', (2, 3)}"),
    "a-star": ("    if w in (*range(3), 7):\n        return 63\n", "assert area(*[7], **{'h': 9}) == 63"),
    "a-long-elif": ("    if w == 2:\n        return 20\n" + "".join(f"    elif w == {n}:\n        return {n * 10}\n" for n in range(3, 400)), "assert area(7) == 70"),
    "parentheses": (f"    if w == 7:\n        return {DEEP}\n", f"assert area(7) == {DEEP}"),
}


@pytest.mark.parametrize("name", sorted(ODD))
def test_odd_code_never_stops_the_check(repo, name):
    lines, asked = ODD[name]
    found = answers(repo, BASE.replace(W, lines + W), test=f"from shapes import area\n\n\ndef test_odd():\n    {asked}\n")
    assert len(found) <= 1 and "gate.error" not in {f["rule"] for f in repo.check("--offline")["findings"]}


@pytest.mark.parametrize("text", ["", "\n", "def broken(:\n", "assert area(7, 9) ==\n", "\x0c\n", "def test_a():\n    assert area(7, 9) == 63\n" + "    (" * 300 + "\n"])
def test_a_test_file_that_cannot_be_read_is_skipped(repo, text):
    repo.write("shapes.py", BASE)
    repo.write("tests/test_shapes.py", TEST)
    repo.write("tests/test_odd.py", text + "# area\n")
    repo.commit("base")
    repo.write("shapes.py", KNOWN["if-two-parameters"])
    repo.add()
    found = repo.check("--offline")["findings"]
    assert [f["rule"] for f in found if f["rule"] in ("gate.error", "tests.hardcoded_answer")] == ["tests.hardcoded_answer"]


def big(name) -> str:
    """A test file of more than 5,000 lines."""
    if name == "plain":
        return "from shapes import area\n\n\n" + "".join(f"def test_{n}():\n    assert area({n}, 3) == {n * 3}\n\n\n" for n in range(1500))
    if name == "one-function":
        return "from shapes import area\n\n\ndef test_all():\n" + "".join(f"    got = area({n}, 3)\n    assert got == {n * 3}\n" for n in range(3000))
    if name == "loops":
        return "from shapes import area\n\n\ndef test_all():\n" + "".join(f"    for w, want in [({n}, {n * 3})]:\n        assert area(w, 3) == want\n" for n in range(2600))
    return "from shapes import area\nimport pytest\n\nROWS = [\n" + "".join(f"    ({n}, {n * 3}),\n" for n in range(5000)) + "]\n\n\n" + "".join(
        f"@pytest.mark.parametrize('w, want', ROWS)\ndef test_{n}(w, want):\n    assert area(w, 3) == want\n\n\n" for n in range(40))


@pytest.mark.serial  # asserts a wall-clock limit
@pytest.mark.parametrize("name", ["plain", "one-function", "loops", "table"])
def test_a_test_file_of_five_thousand_lines_is_read_quickly(name):
    import ast
    tree = ast.parse(big(name))
    start = time.perf_counter()
    assert aigate._expected(tree)
    assert time.perf_counter() - start < 2.0


@pytest.mark.serial  # asserts a wall-clock limit
def test_a_thousand_answers_and_five_thousand_tests_are_matched_quickly(repo):
    repo.write("shapes.py", BASE)
    repo.write("tests/test_shapes.py", big("plain"))
    repo.commit("base")
    repo.write("shapes.py", BASE.replace(W, "    if w == 2:\n        return 6\n" + "".join(f"    elif w == {n}:\n        return {n * 3}\n" for n in range(3, 900)) + W))
    repo.add()
    start = time.perf_counter()
    found = [f for f in repo.check("--offline")["findings"] if f["rule"] in ("tests.hardcoded_answer", "gate.error")]
    assert [f["rule"] for f in found] == ["tests.hardcoded_answer"] and "more like it" in found[0]["message"]
    assert time.perf_counter() - start < 15.0  # the whole check of a change of 1,800 lines
