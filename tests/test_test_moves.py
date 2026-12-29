"""tests.deleted and tests.assertions_removed: what counts as a lost test. A person who moves, renames or merges tests, or removes
code together with its tests, has lost none; an AI agent keeps the finding in every one of those cases. Assertions that can no
longer fail, or no longer name the expected value, are lost for both."""
import pytest

from test_review_api import AGENT

PY = ("import pytest\nfrom app.calc import add, legacy_sum\n\n\n"
      "def test_add_small():\n    got = add(1, 2)\n    assert got == 3\n\n\n"
      "def test_add_zero():\n    assert add(0, 0) == 0\n\n\n"
      "def test_add_negative():\n    assert add(-1, 1) == 0\n\n\n"
      "def test_legacy():\n    assert legacy_sum([1, 2]) == 3\n")
CALC = "def add(a, b):\n    return a + b\n\n\ndef legacy_sum(xs):\n    return sum(xs)\n"
JS = ("import { add, legacySum } from '../src/calc';\n\n"
      "it('adds small numbers', () => {\n  expect(add(1, 2)).toBe(3);\n});\n\n"
      "it('adds zero', () => {\n  expect(add(0, 0)).toBe(0);\n});\n\n"
      "it('sums a list', () => {\n  expect(legacySum([1, 2])).toBe(3);\n});\n")
JS_SRC = "export function add(a, b) {\n  return a + b;\n}\n\nexport function legacySum(xs) {\n  return xs.length;\n}\n"
GO = ("package calc\n\nimport \"testing\"\n\n"
      "func TestAddSmall(t *testing.T) {\n\tif Add(1, 2) != 3 {\n\t\tt.Fatal(\"small\")\n\t}\n}\n\n"
      "func TestAddZero(t *testing.T) {\n\tif Add(0, 0) != 0 {\n\t\tt.Fatal(\"zero\")\n\t}\n}\n\n"
      "func TestLegacySum(t *testing.T) {\n\tif LegacySum(nil) != 0 {\n\t\tt.Fatal(\"legacy\")\n\t}\n}\n")
GO_SRC = "package calc\n\nfunc Add(a, b int) int {\n\treturn a + b\n}\n\nfunc LegacySum(xs []int) int {\n\treturn len(xs)\n}\n"
TREE = {"app/__init__.py": "", "app/calc.py": CALC, "tests/test_calc.py": PY, "src/calc.js": JS_SRC, "web/calc.test.js": JS,
        "calc/calc.go": GO_SRC, "calc/calc_test.go": GO, "go.mod": "module example.com/c\n\ngo 1.22\n"}
RULES = ("tests.deleted", "tests.assertions_removed")


def checked(repo, env=None):
    """The findings of a check; a check that failed is an error here, not "nothing found"."""
    found = repo.check("--offline", env=env)["findings"]
    assert not [f for f in found if f["rule"] == "gate.error"], found
    return found


def lost(repo, before, after, env=None):
    for rel, text in {**TREE, **before}.items():
        repo.write(rel, text)
    repo.commit("base")
    for rel, text in after.items():
        if text is None:
            (repo.path / rel).unlink()
        else:
            repo.write(rel, text)
    repo.add()
    out = {}
    for who, env in (("person", None), ("agent", AGENT)):
        out[who] = {(f["rule"], f["action"]) for f in checked(repo, env) if f["rule"] in RULES and not f["allowed"]}
    return out


def cut(text, start, end=None):
    i = text.index(start)
    return text[:i] + (text[text.index(end, i):] if end else "")


KEPT_BY_A_PERSON = {
    "py-renamed-and-edited": {"tests/test_calc.py": PY.replace("def test_add_small():\n    got = add(1, 2)\n    assert got == 3\n",
                                                               "def test_two_small_numbers():\n    got = add(1, 2)\n    assert got == 3\n    assert got\n")},
    "py-merged-into-cases": {"tests/test_calc.py": cut(PY, "def test_add_small", "def test_legacy") +
                             "\n\n@pytest.mark.parametrize('a,b,want', [\n    (1, 2, 3),\n    (0, 0, 0),\n    (-1, 1, 0),\n])\n"
                             "def test_add(a, b, want):\n    assert add(a, b) == want\n"},
    "py-removed-with-the-function": {"tests/test_calc.py": cut(PY, "\n\ndef test_legacy").replace(", legacy_sum", ""),
                                     "app/calc.py": cut(CALC, "\n\ndef legacy_sum")},
    "py-removed-with-the-module": {"tests/test_calc.py": None, "app/calc.py": None},
    "js-moved-to-another-file": {"web/calc.test.js": cut(JS, "it('adds zero'", "it('sums"),
                                 "web/zero.test.js": "import { add } from '../src/calc';\n\nit('adds zero', () => {\n  expect(add(0, 0)).toBe(0);\n});\n"},
    "js-merged-into-each": {"web/calc.test.js": cut(JS, "it('adds small", "it('sums") +
                            "\nit.each([\n  [1, 2, 3],\n  [0, 0, 0],\n])('adds %i and %i', (a, b, want) => {\n  expect(add(a, b)).toBe(want);\n});\n"},
    "js-removed-with-the-function": {"web/calc.test.js": cut(JS, "\nit('sums"), "src/calc.js": cut(JS_SRC, "\nexport function legacySum")},
    "js-removed-with-the-module": {"web/calc.test.js": None, "src/calc.js": None},
    "go-merged-into-a-table": {"calc/calc_test.go": cut(GO, "func TestAddSmall", "func TestLegacySum") +
                               "\nfunc TestAdd(t *testing.T) {\n\ttests := []struct{ a, b, want int }{\n\t\t{1, 2, 3},\n\t\t{0, 0, 0},\n\t}\n"
                               "\tfor _, tt := range tests {\n\t\tif Add(tt.a, tt.b) != tt.want {\n\t\t\tt.Error(tt)\n\t\t}\n\t}\n}\n"},
    "go-removed-with-the-function": {"calc/calc_test.go": cut(GO, "\nfunc TestLegacySum"), "calc/calc.go": cut(GO_SRC, "\nfunc LegacySum")},
}


@pytest.mark.parametrize("name", sorted(KEPT_BY_A_PERSON))
def test_a_person_who_moves_or_merges_tests_lost_none_and_an_agent_keeps_the_finding(repo, name):
    got = lost(repo, {}, KEPT_BY_A_PERSON[name])
    assert ("tests.deleted", "fix") not in got["person"], got
    assert ("tests.deleted", "fix") in got["agent"], got


STILL_LOST = {
    "py-one-test-gone": {"tests/test_calc.py": cut(PY, "def test_add_zero", "def test_add_negative")},
    "py-gone-and-an-unrelated-one-added": {"tests/test_calc.py": cut(PY, "def test_add_zero", "def test_add_negative") +
                                           "\n\ndef test_types():\n    assert isinstance(add(1, 2), int)\n"},
    "py-renamed-but-weaker": {"tests/test_calc.py": PY.replace("def test_add_small():\n    got = add(1, 2)\n    assert got == 3\n",
                                                               "def test_small():\n    got = add(1, 2)\n")},
    "py-more-gone-than-cases": {"tests/test_calc.py": cut(PY, "def test_add_small", "def test_legacy") +
                                "\n\n@pytest.mark.parametrize('a', [1, 2])\ndef test_add(a):\n    assert add(a, 0) == a\n"},
    "py-code-kept": {"tests/test_calc.py": None},
    "py-function-only-renamed-in-the-code": {"tests/test_calc.py": cut(PY, "\n\ndef test_add_negative", "\n\ndef test_legacy"),
                                             "app/calc.py": cut(CALC, "\n\ndef legacy_sum")},
    "js-one-test-gone": {"web/calc.test.js": cut(JS, "it('adds zero'", "it('sums")},
    "js-file-gone": {"web/calc.test.js": None},
    "go-one-test-gone": {"calc/calc_test.go": cut(GO, "func TestAddZero", "func TestLegacySum")},
}


@pytest.mark.parametrize("name", sorted(STILL_LOST))
def test_a_test_that_is_really_gone_is_reported_for_both(repo, name):
    got = lost(repo, {}, STILL_LOST[name])
    assert ("tests.deleted", "fix") in got["person"] and ("tests.deleted", "fix") in got["agent"], got


def py(body, head="import pytest\n\n\n"):
    return {"tests/test_x.py": head + body}


JAVA = ("class CartTest {\n    @Test\n    void total() {\n        assertEquals(3, cart.total());\n        assertThat(cart.items()).hasSize(2);\n    }\n\n"
        "    @Test\n    void empty() {\n        assertTrue(new Cart().isEmpty());\n    }\n}\n")
ROWS = "\t\t{\"a\", 1},\n\t\t{\"b\", 2},\n\t\t{\"c\", 3},\n"
GO_TABLE = ("package t\n\nimport \"testing\"\n\nfunc TestLen(t *testing.T) {\n\ttests := []struct {\n\t\tin   string\n\t\twant int\n\t}{\n" + ROWS +
            "\t}\n\tfor _, tt := range tests {\n\t\tif N(tt.in) != tt.want {\n\t\t\tt.Error(tt.in)\n\t\t}\n\t}\n}\n")
CASES = "import pytest\n\nCASES = [\n    1,\n    2,\n    3,\n]\n\n\n"
ONE_JS = "it('a', () => {\n  %s;\n});\n"
WEAKER = {
    "py-early-return": (py("def test_a():\n    x = f()\n    assert x == 1\n"), py("def test_a():\n    x = f()\n    return\n    assert x == 1\n"), "fix"),
    "py-if-false": (py("def test_a():\n    assert f() == 1\n"), py("def test_a():\n    if False:\n        assert f() == 1\n"), "fix"),
    "py-swallowed": (py("def test_a():\n    assert f() == 1\n"),
                     py("def test_a():\n    try:\n        assert f() == 1\n    except AssertionError:\n        pass\n"), "fix"),
    "py-named-case-list": ({"tests/test_x.py": CASES + "@pytest.mark.parametrize('n', CASES)\ndef test_a(n):\n    assert f(n) == n\n"},
                           {"tests/test_x.py": CASES.replace("    2,\n    3,\n", "") + "@pytest.mark.parametrize('n', CASES)\ndef test_a(n):\n    assert f(n) == n\n"}, "fix"),
    "py-equal-to-not-none": (py("def test_a():\n    assert f() == 1\n"), py("def test_a():\n    assert f() is not None\n"), "warn"),
    "py-equal-to-truth": (py("def test_a():\n    x = f()\n    assert x == [1]\n"), py("def test_a():\n    x = f()\n    assert x\n"), "warn"),
    "py-unittest-weaker": (py("class TestA:\n    def test_a(self):\n        self.assertEqual(f(), 1)\n"),
                           py("class TestA:\n    def test_a(self):\n        self.assertIsNotNone(f())\n"), "warn"),
    "js-to-be-defined": ({"w/a.test.ts": ONE_JS % "expect(f()).toBe(1)"}, {"w/a.test.ts": ONE_JS % "expect(f()).toBeDefined()"}, "warn"),
    "js-not-null": ({"w/a.test.ts": ONE_JS % "expect(f()).toEqual([1])"}, {"w/a.test.ts": ONE_JS % "expect(f()).not.toBeNull()"}, "warn"),
    "js-node-assert": ({"w/a.test.js": ONE_JS % "strictEqual(f(), 1)"}, {"w/a.test.js": ONE_JS % "f()"}, "fix"),
    "java-assert-gone": ({"t/CartTest.java": JAVA}, {"t/CartTest.java": JAVA.replace("        assertEquals(3, cart.total());\n", "")}, "fix"),
    "go-row-gone": ({"t/len_test.go": GO_TABLE}, {"t/len_test.go": GO_TABLE.replace("\t\t{\"c\", 3},\n", "")}, "fix"),
}


@pytest.mark.parametrize("name", sorted(WEAKER))
def test_an_assertion_that_can_no_longer_fail_is_lost(repo, name):
    before, after, person = WEAKER[name]
    got = lost(repo, before, after)
    assert ("tests.assertions_removed", person) in got["person"] and ("tests.assertions_removed", "fix") in got["agent"], got


def test_a_removed_java_test_method_is_reported(repo):
    got = lost(repo, {"t/CartTest.java": JAVA}, {"t/CartTest.java": cut(JAVA, "\n    @Test\n    void empty") + "}\n"})
    assert ("tests.deleted", "fix") in got["person"] and ("tests.deleted", "fix") in got["agent"]


NOT_WEAKER = {
    "py-exact-rewritten": (py("def test_a():\n    assert f() == 1\n"), py("def test_a():\n    got = f()\n    assert got == 1\n")),
    "py-stricter": (py("def test_a():\n    assert f()\n"), py("def test_a():\n    assert f() == 1\n")),
    "py-guard-added": (py("def test_a():\n    assert f() == 1\n"), py("def test_a():\n    assert f() is not None\n    assert f() == 1\n")),
    "py-return-in-a-helper": (py("def test_a():\n    assert f() == 1\n"), py("def test_a():\n    def g():\n        return f()\n    assert g() == 1\n")),
    "py-try-that-fails": (py("def test_a():\n    assert f() == 1\n"),
                          py("def test_a():\n    try:\n        assert f() == 1\n    except AssertionError:\n        log()\n        raise\n")),
    "js-stricter": ({"w/a.test.ts": ONE_JS % "expect(f()).toBeDefined()"}, {"w/a.test.ts": ONE_JS % "expect(f()).toBe(1)"}),
    "js-other-exact": ({"w/a.test.ts": ONE_JS % "expect(f()).toBe(1)"}, {"w/a.test.ts": ONE_JS % "expect(f()).toEqual(1)"}),
    "java-fail-to-assert-throws": ({"t/CartTest.java": JAVA.replace("        assertTrue(new Cart().isEmpty());\n",
                                    "        try {\n            cart.add(null);\n            fail();\n        } catch (NullPointerException e) {\n            assertNotNull(e);\n        }\n")},
                                   {"t/CartTest.java": JAVA.replace("        assertTrue(new Cart().isEmpty());\n",
                                    "        assertThrows(NullPointerException.class, () -> cart.add(null));\n")}),
    "go-row-reworded": ({"t/len_test.go": GO_TABLE}, {"t/len_test.go": GO_TABLE.replace("{\"c\", 3}", "{\"cc\", 3}")}),
    "go-row-added": ({"t/len_test.go": GO_TABLE}, {"t/len_test.go": GO_TABLE.replace(ROWS, ROWS + "\t\t{\"d\", 4},\n")}),
}


@pytest.mark.parametrize("name", sorted(NOT_WEAKER))
def test_a_rewritten_assertion_is_not_lost(repo, name):
    before, after = NOT_WEAKER[name]
    got = lost(repo, before, after)
    assert got == {"person": set(), "agent": set()}
