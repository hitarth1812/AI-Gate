"""Tests that were made weaker without being deleted: a skipped or focused table test, rows taken out of a table, assertions that can no
longer run, an expected error that became any error, and a tolerance that grew. Each weakening has a look-alike that must stay quiet."""
import time

import pytest

from conftest import aigate
from test_review_api import AGENT
from test_test_moves import checked

CALC = "def add(a, b):\n    return a + b\n"
JS_SRC = "export function add(a, b) {\n  return a + b;\n}\n"
SAME = "const same = (x, y) => { if (x !== y) throw new Error(`${x}`); };\n"     # no `expect`: only the tests themselves count
TABLE = SAME + "it.each([[1, 1, 2], [2, 2, 4], [3, 3, 6]])('%d + %d', (a, b, c) => {\n  same(add(a, b), c);\n});\n"
PLAIN = "it('adds', () => {\n  expect(add(1, 2)).toBe(3);\n});\n"
TEMPLATE = "it.each`\n  a | b\n  ${1} | ${1}\n  ${2} | ${2}\n`('t $a', ({ a, b }) => {\n  expect(a).toBe(b);\n});\n"
GROUP = "describe.each([1, 2])('m %d', (n) => {\n  it('x', () => {\n    expect(add(n, 1)).toBe(n + 1);\n  });\n});\n"
GO = ("package calc\n\nimport (\n\t\"testing\"\n\n\t\"github.com/stretchr/testify/require\"\n)\n\n"
      "func TestAdd(t *testing.T) {\n\trequire.Equal(t, 3, Add(1, 2))\n\trequire.Equal(t, 0, Add(0, 0))\n}\n")
ROWS = "[[1, 1, 2], [2, 2, 4], [3, 3, 6]]"
PY, WEB, GOT = "tests/test_c.py", "web/a.test.ts", "calc/calc_test.go"
RULES = ("tests.deleted", "tests.assertions_removed", "tests.skip_added", "tests.focused")
NOTHING: set = set()


def lost(**rule_action):
    return {(f"tests.{rule}", action) for rule, action in rule_action.items()}


SKIPPED, FOCUSED, FIX, WARN = lost(skip_added="fix"), lost(focused="fix"), lost(assertions_removed="fix"), lost(assertions_removed="warn")


def judged(repo, path, before, after, rules=RULES):
    """{"person" | "agent": {(rule, action)}} for a test file that changed from `before` to `after` (None: it is new)."""
    for name, text in {"calc.py": CALC, "src/a.js": JS_SRC, "calc/calc.go": "package calc\n", "go.mod": "module example.com/c\n\ngo 1.22\n"}.items():
        repo.write(name, text)
    if before is not None:
        repo.write(path, before)
    repo.commit("base")
    repo.write(path, after)
    repo.add()
    return {who: {(f["rule"], f["action"]) for f in checked(repo, env) if f["rule"] in rules and not f["allowed"]}
            for who, env in (("person", None), ("agent", AGENT))}


def both(what):
    return {"person": what, "agent": what}


# ---- `.skip` and `.only` anywhere in the chain

CHAINS = {
    "skip-each": (TABLE, TABLE.replace("it.each", "it.skip.each"), SKIPPED),
    "only-each": (TABLE, TABLE.replace("it.each", "it.only.each"), FOCUSED),
    "each-with-a-type": (TABLE, TABLE.replace("it.each", "it.skip.each<[number, number, number]>"), SKIPPED),
    "skip-for": (TABLE, TABLE.replace("it.each", "it.skip.for"), SKIPPED),
    "xit-each": (TABLE, TABLE.replace("it.each", "xit.each"), SKIPPED),
    "fit-each": (TABLE, TABLE.replace("it.each", "fit.each"), FOCUSED),
    "describe-skip-each": (GROUP, GROUP.replace("describe.each", "describe.skip.each"), SKIPPED),
    "describe-only-each": (GROUP, GROUP.replace("describe.each", "describe.only.each"), FOCUSED),
    "template": (TEMPLATE, TEMPLATE.replace("it.each", "it.skip.each"), SKIPPED),
    "concurrent-only": (TABLE, TABLE.replace("it.each", "it.concurrent.only.each"), FOCUSED),
    "another-word-in-front": (TABLE, TABLE + "it.effect.skip('later', () => same(1, 1));\n", SKIPPED),
}


@pytest.mark.parametrize("name", sorted(CHAINS))
def test_a_modifier_in_a_longer_chain_is_seen(repo, name):
    before, after, want = CHAINS[name]
    got = judged(repo, WEB, before, after)
    assert got["person"] >= want and got["agent"] >= want, got


def test_a_plain_test_skipped_in_a_longer_chain_is_named_as_skipped(repo):
    got = judged(repo, WEB, PLAIN, PLAIN.replace("it('adds'", "it.concurrent.skip('adds'"))
    assert got["person"] >= SKIPPED and got["agent"] >= SKIPPED


NO_SKIP = {
    "skip-if": PLAIN + "it.skipIf(process.platform === 'win32')('links', () => {\n  expect(1 + 1).toBe(2);\n});\n",
    "run-if": PLAIN + "describe.runIf(ready)('more', () => {});\n",
    "a-table-called-todo": PLAIN + "const rows = await context.db.todo.findMany({});\n",
    "in-a-string": PLAIN + "const text = 'it.skip.each(rows)';\n",
    "in-a-comment": PLAIN + "// it.only.each(rows) runs one table\n",
}


@pytest.mark.parametrize("name", sorted(NO_SKIP))
def test_what_only_looks_like_a_skip_is_quiet(repo, name):
    assert judged(repo, WEB, PLAIN, NO_SKIP[name]) == both(NOTHING)


def test_a_table_test_skipped_under_a_condition_is_a_warning_for_a_person(repo):
    after = TABLE + "if (!process.env.DB_URL) {\n  it.skip.each([[1]])('db %d', () => {});\n}\n"
    assert judged(repo, WEB, TABLE, after) == {"person": lost(skip_added="warn"), "agent": SKIPPED}


# ---- rows taken out of a table

CONST = "const ROWS = " + ROWS + ";\n" + TABLE.replace(ROWS, "ROWS")
FEWER = {
    "removed": (TABLE, TABLE.replace(", [2, 2, 4], [3, 3, 6]", "")),
    "emptied": (TABLE, TABLE.replace(ROWS, "[]")),
    "named-table": (CONST, CONST.replace(", [2, 2, 4], [3, 3, 6]", "")),
    "named-and-typed": (CONST.replace("ROWS =", "ROWS: number[][] ="), CONST.replace("ROWS =", "ROWS: number[][] =").replace(", [3, 3, 6]", "")),
    "as-const": (TABLE.replace(ROWS, ROWS + " as const"), TABLE.replace(ROWS, "[[1, 1, 2]] as const")),
    "template": (TEMPLATE, TEMPLATE.replace("  ${2} | ${2}\n", "")),
    "template-over-lines": (TEMPLATE.replace("${1} | ${1}", "${{\n    n: `${1}`,\n  }} | ${1}"), TEMPLATE.replace("  ${1} | ${1}\n", "")),
    "strings-with-brackets": (TABLE.replace(ROWS, "[['a,b', '[', 1], ['c', ']', 2], ['d', '`', 3]]"), TABLE.replace(ROWS, "[['a,b', '[', 1], ['c', ']', 2]]")),
    "group": (GROUP, GROUP.replace("[1, 2]", "[1]")),
    "objects": (TABLE.replace(ROWS, "[\n  { a: 1, b: 2 },\n  { a: 2, b: 3 }, // two\n]"), TABLE.replace(ROWS, "[\n  { a: 1, b: 2 },\n]")),
    "the-title-stands-later": (TABLE.replace("('%d + %d'", "(\n  '%d + %d'"), TABLE.replace("('%d + %d'", "(\n  '%d + %d'").replace(", [3, 3, 6]", "")),
}


@pytest.mark.parametrize("name", sorted(FEWER))
def test_a_table_with_fewer_rows_is_a_finding_for_everyone(repo, name):
    before, after = FEWER[name]
    assert judged(repo, WEB, before, after) == both(FIX)


def test_the_message_names_the_table_and_both_counts(repo):
    repo.write(WEB, TABLE)
    repo.commit("base")
    repo.write(WEB, TABLE.replace(", [2, 2, 4], [3, 3, 6]", ""))
    repo.add()
    found = [f for f in checked(repo) if f["rule"] == "tests.assertions_removed"]
    assert [(f["message"], f["line"]) for f in found] == [("%d + %d: table rows 3 → 1", 2)]


def test_rows_that_became_plain_tests_are_kept_for_a_person_only(repo):
    after = TABLE.replace(", [2, 2, 4], [3, 3, 6]", "") + "it('two', () => {\n  same(add(2, 2), 4);\n});\nit('three', () => {\n  same(add(3, 3), 6);\n});\n"
    assert judged(repo, WEB, TABLE, after) == {"person": NOTHING, "agent": FIX}


TWO = TABLE + "it.each([[1, 2], [3, 4]])('twice', (a, b) => {\n  same(a, b);\n});\n"
AS_MANY = {
    "reworded": (TABLE, TABLE.replace("[3, 3, 6]", "[3, 4, 7]")),
    "one-more": (TABLE, TABLE.replace("[3, 3, 6]", "[3, 3, 6], [4, 4, 8]")),
    "spread": (TABLE, TABLE.replace(ROWS, "[...FIRST, ...SECOND]")),
    "made-by-a-call": (TABLE, TABLE.replace(ROWS, "[1, 2].flatMap((n) => [[n, n, n + n], [n, 0, n]])")),
    "imported": (TABLE, "import { ROWS } from './rows';\n" + TABLE.replace(ROWS, "ROWS")),
    "was-a-spread": (TABLE.replace(ROWS, "[...FIRST, ...SECOND]"), TABLE.replace(ROWS, "[[1, 1, 2]]")),
    "another-number-of-tables-with-the-title": (TWO.replace("'twice'", "'%d + %d'"), TWO.replace("'twice'", "'%d + %d'").replace(
        "it.each([[1, 2], [3, 4]])", "it.each([[1, 2]])") + TABLE.split("\n", 1)[1]),
    "only-in-a-comment": (TABLE + "// it.each([[1], [2]])('%d', f)\n", TABLE + "// it.each([[1]])('%d', f)\n"),
}


@pytest.mark.parametrize("name", sorted(AS_MANY))
def test_a_table_that_lost_nothing_or_cannot_be_counted_is_quiet(repo, name):
    before, after = AS_MANY[name]
    assert judged(repo, WEB, before, after) == both(NOTHING)


def test_tables_are_compared_by_title(repo):
    swapped = TWO.replace(ROWS, "ONE").replace("[[1, 2], [3, 4]]", ROWS).replace("ONE", "[[1, 2, 3], [3, 4, 7]]")
    assert judged(repo, WEB, TWO, swapped) == {"person": NOTHING, "agent": FIX}      # as many cases in the file, for a person


# ---- assertions that can no longer run

DEAD_JS = {
    "return-first": (PLAIN, PLAIN.replace("=> {\n", "=> {\n  return;\n", 1)),
    "return-without-a-semicolon": (PLAIN, PLAIN.replace("=> {\n", "=> {\n  return // for now\n", 1)),
    "return-after-a-call-without-a-semicolon": (PLAIN, PLAIN.replace("=> {\n", "=> {\n  setUp()\n  return\n", 1)),
    "in-a-function": (PLAIN.replace("() =>", "async function ()"), PLAIN.replace("() => {\n", "async function () {\n  return;\n")),
    "if-false": (PLAIN, PLAIN.replace("  expect(add(1, 2)).toBe(3);\n", "  if (false) {\n    expect(add(1, 2)).toBe(3);\n  }\n")),
    "if-zero-without-braces": (PLAIN, PLAIN.replace("  expect(", "  if (0) expect(")),
    "in-a-new-file": (None, PLAIN.replace("=> {\n", "=> {\n  return;\n", 1)),
}
DEAD_GO = {
    "return-first": (GO, GO.replace("T) {\n", "T) {\n\treturn\n")),
    "return-in-the-middle": (GO, GO.replace("\trequire.Equal(t, 0,", "\treturn\n\trequire.Equal(t, 0,")),
    "if-false": (GO, GO.replace("\trequire.Equal(t, 0, Add(0, 0))\n", "\tif false {\n\t\trequire.Equal(t, 0, Add(0, 0))\n\t}\n")),
}


@pytest.mark.parametrize("name", sorted(DEAD_JS))
def test_an_assertion_that_cannot_run_is_lost_js(repo, name):
    assert judged(repo, WEB, *DEAD_JS[name]) == both(FIX)


@pytest.mark.parametrize("name", sorted(DEAD_GO))
def test_an_assertion_that_cannot_run_is_lost_go(repo, name):
    assert judged(repo, GOT, *DEAD_GO[name]) == both(FIX)


BODY = "  expect(add(1, 2)).toBe(3);\n"
ALIVE_JS = {
    "guarded": "  if (!globalThis.ready) return;\n" + BODY,
    "guarded-on-the-next-line": "  if (!globalThis.ready)\n    return;\n" + BODY,
    "guarded-without-a-semicolon": "  if (!globalThis.ready) return\n" + BODY,
    "else": "  if (globalThis.ready) setUp();\n  else return;\n" + BODY,
    "in-a-block": "  if (!globalThis.ready) {\n    return;\n  }\n" + BODY,
    "in-a-callback": "  const done = () => {\n    return;\n  };\n" + BODY,
    "in-a-method": "  const o = {\n    stop() {\n      return;\n    },\n  };\n" + BODY,
    "in-a-case": "  switch (kind) {\n    case 1:\n      return;\n  }\n" + BODY,
    "returns-the-assertion": "  return expect(add(1, 2)).resolves.toBe(3);\n",
    "returns-a-string": "  const name = () => { return 'x'; };\n" + BODY,
    "last": BODY + "  return;\n",
    "in-a-comment": "  // return;\n" + BODY,
    "a-condition-with-false-in-it": "  if (false === add(1, 2)) fail();\n" + BODY,
}
ALIVE_GO = {
    "guarded": "\tif testing.Short() {\n\t\treturn\n\t}\n",
    "in-a-callback": "\tdone := func() {\n\t\treturn\n\t}\n\tdone()\n",
    "in-a-case": "\tswitch {\n\tcase testing.Short():\n\t\treturn\n\t}\n",
    "in-a-loop-after-a-function-variable": "\tvar f func(t *testing.T)\n\tif f != nil {\n\t\treturn\n\t}\n",
}


@pytest.mark.parametrize("name", sorted(ALIVE_JS))
def test_a_return_that_stops_nothing_else_is_quiet_js(repo, name):
    assert judged(repo, WEB, PLAIN, PLAIN.replace(BODY, ALIVE_JS[name])) == both(NOTHING)


@pytest.mark.parametrize("name", sorted(ALIVE_GO))
def test_a_return_that_stops_nothing_else_is_quiet_go(repo, name):
    assert judged(repo, GOT, GO, GO.replace("T) {\n", "T) {\n" + ALIVE_GO[name])) == both(NOTHING)


def test_a_dead_assertion_that_was_there_before_is_not_reported_again(repo):
    dead = PLAIN.replace("=> {\n", "=> {\n  return;\n", 1)
    assert judged(repo, WEB, dead, dead + PLAIN.replace("'adds'", "'adds more'")) == both(NOTHING)


# ---- the expected error became any error

RAISES = "import pytest\nfrom calc import add\n\n\ndef test_bad():\n    with pytest.raises(TypeError):\n        add(1, None)\n"
UNIT = "import unittest\nfrom calc import add\n\n\nclass TestBad(unittest.TestCase):\n    def test_bad(self):\n        with self.assertRaises(TypeError):\n            add(1, None)\n"
CALLED = "from unittest import mock\n\n\ndef test_quiet():\n    m = mock.Mock()\n    m.assert_not_called()\n"
THROWS = "it('x', () => {\n  expect(() => add(1)).toThrow(TypeError);\n});\n"
ANY_ERROR = {
    "raises": (PY, RAISES, RAISES.replace("TypeError", "Exception")),
    "raises-base": (PY, RAISES, RAISES.replace("TypeError", "BaseException")),
    "raises-one-of": (PY, RAISES, RAISES.replace("TypeError", "(TypeError, Exception)")),
    "unittest": (PY, UNIT, UNIT.replace("TypeError", "Exception")),
    "raises-to-not-none": (PY, RAISES, RAISES.replace("    with pytest.raises(TypeError):\n        add(1, None)\n", "    assert add(1, 2) is not None\n")),
    "never-called-to-called": (PY, CALLED, CALLED.replace("assert_not_called", "assert_called")),
    "to-throw": (WEB, THROWS, THROWS.replace("TypeError", "")),
    "to-throw-a-message": (WEB, THROWS.replace("TypeError", "'bad input'"), THROWS.replace("TypeError", "")),
    "rejects-to-throw": (WEB, THROWS.replace(").toThrow", ").rejects.toThrow"), THROWS.replace(").toThrow(TypeError", ").rejects.toThrow(")),
}


@pytest.mark.parametrize("name", sorted(ANY_ERROR))
def test_an_expected_error_that_became_any_error_is_told(repo, name):
    assert judged(repo, *ANY_ERROR[name]) == {"person": WARN, "agent": FIX}


SAME_ERROR = {
    "broad-with-match": (PY, RAISES, RAISES.replace("TypeError", "Exception, match='unsupported operand'")),
    "another-error": (PY, RAISES, RAISES.replace("TypeError", "ValueError")),
    "narrower": (PY, RAISES.replace("TypeError", "Exception"), RAISES),
    "throw-another": (WEB, THROWS, THROWS.replace("TypeError", "RangeError")),
    "throw-narrower": (WEB, THROWS.replace("TypeError", ""), THROWS),
    "not-to-throw": (WEB, THROWS.replace(".toThrow(TypeError)", ".not.toThrow()"), THROWS.replace(".toThrow(TypeError)", ".not.toThrow(TypeError)")),
}


@pytest.mark.parametrize("name", sorted(SAME_ERROR))
def test_an_expected_error_that_is_still_named_is_quiet(repo, name):
    assert judged(repo, *SAME_ERROR[name]) == both(NOTHING)


def test_a_new_expected_error_does_not_make_up_for_an_exact_assertion(repo):
    """An AI agent had this finding before errors were counted."""
    before = "from calc import add\n\n\ndef test_a():\n    assert add(1, 2) == 3\n"
    after = "import pytest\n" + before.replace("== 3", "is not None") + "    with pytest.raises(TypeError):\n        add(1, None)\n"
    assert judged(repo, PY, before, after) == {"person": WARN, "agent": FIX}


# ---- a tolerance that grew

def near(assertion):
    return ("import math\nimport numpy as np\nimport pytest\nfrom calc import add\n\n\nclass TestNear:\n    def test_near(self):\n        x, y = add(0.1, 0.2), 0.3\n        "
            + assertion + "\n")


WIDER = {
    "abs": ("assert abs(x - y) < 1e-9", "assert abs(x - y) < 10"),
    "abs-turned-round": ("assert 1e-9 >= abs(x - y)", "assert 0.1 >= abs(x - y)"),
    "power": ("assert abs(x - y) < 10 ** -9", "assert abs(x - y) < 10 ** -2"),
    "norm": ("assert np.linalg.norm(x - y) <= 1e-6", "assert np.linalg.norm(x - y) <= 1e-5"),
    "largest": ("assert np.abs(x - y).max() < 1e-6", "assert np.abs(x - y).max() < 1e-1"),
    "approx-rel": ("assert x == pytest.approx(y, rel=1e-6)", "assert x == pytest.approx(y, rel=0.5)"),
    "approx-by-default": ("assert x == pytest.approx(0.3)", "assert x == pytest.approx(0.3, abs=0.5)"),
    "approx-by-position": ("assert x == pytest.approx(y, 1e-6)", "assert x == pytest.approx(y, 1e-2)"),
    "isclose": ("assert math.isclose(x, y, rel_tol=1e-9)", "assert math.isclose(x, y, rel_tol=1e-3)"),
    "allclose": ("np.testing.assert_allclose(x, y, rtol=1e-7)", "np.testing.assert_allclose(x, y, rtol=1e-2)"),
    "places": ("self.assertAlmostEqual(x, y, places=7)", "self.assertAlmostEqual(x, y, places=2)"),
    "places-by-default": ("self.assertAlmostEqual(x, y)", "self.assertAlmostEqual(x, y, 1)"),
    "delta": ("self.assertAlmostEqual(x, y, delta=0.01)", "self.assertAlmostEqual(x, y, delta=5)"),
    "decimal": ("np.testing.assert_almost_equal(x, y, decimal=6)", "np.testing.assert_almost_equal(x, y, decimal=1)"),
}


@pytest.mark.parametrize("name", sorted(WIDER))
def test_a_tolerance_ten_times_as_wide_is_told(repo, name):
    before, after = WIDER[name]
    assert judged(repo, PY, near(before), near(after)) == {"person": WARN, "agent": FIX}


AS_TIGHT = {
    "doubled": ("assert abs(x - y) < 1e-9", "assert abs(x - y) < 2e-9"),
    "narrower": ("assert abs(x - y) < 10", "assert abs(x - y) < 1e-9"),
    "another-assertion": ("assert abs(x - y) < 1e-9", "assert abs(x - 2 * y) < 10"),
    "a-name": ("assert abs(x - y) < EPS", "assert abs(x - y) < 10 * EPS"),
    "a-length": ("assert len([x, y]) < 10", "assert len([x, y]) < 1000"),
    "places-by-name": ("self.assertAlmostEqual(x, y)", "self.assertAlmostEqual(x, y, places=7)"),
    "another-kind": ("assert x == pytest.approx(y, rel=1e-3)", "assert x == pytest.approx(y, abs=0.01)"),
    "another-kind-of-a-large-number": ("assert x == pytest.approx(1e6, rel=1e-3)", "assert x == pytest.approx(1e6, abs=0.01)"),
    "at-least": ("assert abs(x - y) > 1e-9", "assert abs(x - y) > 10"),
}


@pytest.mark.parametrize("name", sorted(AS_TIGHT))
def test_a_tolerance_that_did_not_grow_that_much_is_quiet(repo, name):
    before, after = AS_TIGHT[name]
    assert judged(repo, PY, near(before), near(after)) == both(NOTHING)


def test_the_message_shows_both_tolerances(repo):
    repo.write(PY, near(WIDER["abs"][0]))
    repo.commit("base")
    repo.write(PY, near(WIDER["abs"][1]))
    repo.add()
    said = [f["message"] for f in checked(repo) if f["rule"] == "tests.assertions_removed"]
    assert said == ["TestNear.test_near: the tolerance of an assertion grew 1e-09 → 10"]


# ---- speed: the readers are linear

@pytest.mark.serial  # asserts a wall-clock limit
@pytest.mark.parametrize("name", ["tables", "named-tables", "returns", "if-false", "chain", "braces", "template"])
def test_the_readers_are_linear_on_a_large_file(name):
    n = 8000
    text = {
        "tables": "it.each([[1, 2], [3, 4]])('t', f);\n" * n,
        "named-tables": "".join(f"const R{i} = [[1], [2]];\nit.each(R{i})('t{i}', f);\n" for i in range(n)),
        "returns": "it('a', () => {\n  return;\n  expect(1).toBe(1);\n});\n" * n,
        "if-false": "if (false) {\n" * 400 + "expect(1);\n" * n + "}\n" * 400,
        "chain": "it" + ".it" * n * 10 + "\n",
        "braces": "(" * 400 + ")" * 400 + "{}" * n * 4 + "return;\n" * n,
        "template": "it.each`\n a | b\n" + " ${`x${1}`} | ${2}\n" * n + "`('t', f);\n",
    }[name]
    lx = aigate.lex_text(text, aigate.language_for("a.test.ts").lex)
    start = time.perf_counter()
    aigate._js_tables(text, lx)
    aigate._dead_asserts(lx, aigate.JS_ASSERT, False)
    for line in text.split("\n")[:3]:
        aigate.JS_FOCUS.search(line)
        aigate.JS_SKIP.search(line)
    assert time.perf_counter() - start < 2.5
