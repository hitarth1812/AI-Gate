"""tests.skip_added in Python: an xfail with a condition and a skip that sits under a condition in the body are warnings for a person, like
skipif. Every skip that applies to the test has to be conditional. An AI agent keeps the FIX in every case."""
import pytest

from test_skip_conditional import HINT, verdicts

HEAD = "import os\nimport sys\nimport unittest\n\nimport pytest\n\n\n"
WIN = 'sys.platform == "win32"'
T = "def test_a():\n    assert sys.x == 1\n"


def body(lines, args="tmp_path"):
    return f"def test_a({args}):\n" + "".join(f"    {ln}\n" for ln in lines.split("\n")) + "    assert tmp_path.exists()\n"


SOFT = {
    "xfail-condition": f'@pytest.mark.xfail({WIN}, reason="Expected to fail on Windows")\n' + T,
    "xfail-condition-keyword": f'@pytest.mark.xfail(condition={WIN}, reason="no symlinks", strict=True)\n' + T,
    "xfail-and-skipif": f'@pytest.mark.xfail({WIN}, reason="x")\n@pytest.mark.skipif(os.name == "nt", reason="y")\n' + T,
    "xfail-in-an-alias": f'on_windows = pytest.mark.xfail({WIN}, reason="no symlinks")\n\n\n@on_windows\n' + T,
    "xfail-alias-called": f'xf = pytest.mark.xfail\n\n\n@xf({WIN}, reason="no symlinks")\n' + T,
    "xfail-in-pytestmark": f'pytestmark = [pytest.mark.xfail({WIN}, reason="no symlinks")]\n\n\n' + T,
    "skip-in-except": body("try:\n    os.symlink(tmp_path, tmp_path / 'l')\nexcept OSError:\n    pytest.skip('File symlinks unavailable')"),
    "skip-in-except-tuple": body("try:\n    os.symlink(tmp_path, tmp_path / 'l')\nexcept (OSError, NotImplementedError) as e:\n    pytest.skip(str(e))"),
    "skip-in-if": body(f"if {WIN}:\n    pytest.skip('posix only')"),
    "skip-in-else": body(f"if {WIN}:\n    pass\nelse:\n    pytest.skip('Windows only')"),
    "xfail-in-if": body(f"if {WIN}:\n    pytest.xfail('Expected to fail on Windows')"),
    "raise-skiptest": body(f"if {WIN}:\n    raise unittest.SkipTest('posix only')"),
    "two-guarded": body(f"if {WIN}:\n    pytest.skip('a')\nif os.name == 'nt':\n    pytest.skip('b')"),
    "guarded-and-skipif": f'@pytest.mark.skipif({WIN}, reason="x")\n' + body("if os.name == 'nt':\n    pytest.skip('b')"),
    "skiptest-method": f"class T(unittest.TestCase):\n    def test_a(self):\n        if {WIN}:\n            self.skipTest('posix only')\n        self.assertEqual(sys.x, 1)\n",
}


@pytest.mark.parametrize("name", sorted(SOFT))
def test_a_skip_with_a_condition_is_a_warning_for_a_person_only(repo, name):
    person, agent, hints = verdicts(repo, HEAD + SOFT[name])
    assert (person, agent) == (["warn"], ["fix"]) and HINT in hints[0]


@pytest.mark.parametrize("name", ["xfail-condition", "skip-in-except"])
def test_the_same_for_a_test_that_exists_already(repo, name):
    repo.write("tests/test_m.py", HEAD + (T if name.startswith("xfail") else body("pass")))
    repo.commit("a test")
    assert verdicts(repo, HEAD + SOFT[name])[:2] == (["warn"], ["fix"])


COND = f'@pytest.mark.skipif({WIN}, reason="x")\n'
XFAIL = f'@pytest.mark.xfail({WIN}, reason="x")\n'
GUARDED = body(f"if {WIN}:\n    pytest.skip('posix only')")
FIRM = {
    # no condition
    "xfail": '@pytest.mark.xfail(reason="bug")\n' + T,
    "xfail-bare": "@pytest.mark.xfail\n" + T,
    "xfail-true": '@pytest.mark.xfail(True, reason="x")\n' + T,
    "xfail-condition-true": '@pytest.mark.xfail(condition=True, reason="x")\n' + T,
    "xfail-constant-expression": '@pytest.mark.xfail(1 == 1, reason="x")\n' + T,
    "xfail-raises": "@pytest.mark.xfail(raises=ValueError)\n" + T,
    "xfail-unpacked": "ARGS = (True,)\n\n\n@pytest.mark.xfail(*ARGS)\n" + T,
    "skip": '@pytest.mark.skip(reason="x")\n' + T,
    "expected-failure": "@unittest.expectedFailure\n" + T,
    "skip-in-body": body("pytest.skip('x')"),
    "skip-under-if-true": body("if True:\n    pytest.skip('x')"),
    "skip-under-if-not-false": body("if not False:\n    pytest.skip('x')"),
    "skip-under-with": body("with open(tmp_path):\n    pytest.skip('x')"),
    # the reason says that the test is bad
    "xfail-flaky": f'@pytest.mark.xfail({WIN}, reason="flaky")\n' + T,
    "guarded-broken": body(f"if {WIN}:\n    pytest.skip('broken since the last release')"),
    "guarded-todo": body(f"if {WIN}:\n    pytest.skip('TODO: port')"),
    "guarded-fails": body(f"if {WIN}:\n    pytest.skip('fails here')"),
    # a handler that hides the failure of the test
    "except-exception": body("try:\n    assert run(tmp_path)\nexcept Exception:\n    pytest.skip('x')"),
    "except-assertion": body("try:\n    assert run(tmp_path)\nexcept AssertionError:\n    pytest.skip('x')"),
    "except-tuple-with-assertion": body("try:\n    assert run(tmp_path)\nexcept (OSError, AssertionError):\n    pytest.skip('x')"),
    "except-bare": body("try:\n    assert run(tmp_path)\nexcept:\n    pytest.skip('x')"),
    "except-exception-then-if": body(f"try:\n    assert run(tmp_path)\nexcept Exception:\n    if {WIN}:\n        pytest.skip('x')"),
    # one conditional skip does not excuse another skip that always applies
    "module-skip-and-skipif": "pytestmark = pytest.mark.skip\n\n\n" + COND + T,
    "module-skip-and-xfail-condition": 'pytestmark = pytest.mark.skip(reason="x")\n\n\n' + XFAIL + T,
    "module-skip-and-guarded": "pytestmark = [pytest.mark.skip]\n\n\n" + GUARDED,
    "class-skip-and-skipif": "@pytest.mark.skip\nclass TestA:\n    " + COND + "    def test_a(self):\n        assert sys.x == 1\n",
    "class-pytestmark-and-xfail": "class TestA:\n    pytestmark = pytest.mark.skip\n\n    " + XFAIL + "    def test_a(self):\n        assert sys.x == 1\n",
    "alias-skip-and-skipif": 'later = pytest.mark.skip(reason="x")\n\n\n@later\n' + COND + T,
    "alias-xfail-and-guarded": 'later = pytest.mark.xfail(reason="x")\n\n\n@later\n' + GUARDED,
    "decorator-skip-and-guarded": "@pytest.mark.skip\n" + GUARDED,
    "guarded-and-unguarded": body(f"if {WIN}:\n    pytest.skip('a')\npytest.skip('b')"),
}


@pytest.mark.parametrize("name", sorted(FIRM))
def test_everything_else_stays_a_fix_for_everyone(repo, name):
    assert verdicts(repo, HEAD + FIRM[name])[:2] == (["fix"], ["fix"])


def test_a_guarded_skip_in_a_test_that_a_module_mark_already_skips_stays_a_fix(repo):
    mark = "pytestmark = pytest.mark.skip\n\n\n"
    repo.write("tests/test_m.py", HEAD + mark + body("pass"))
    repo.commit("a skipped test")
    assert verdicts(repo, HEAD + mark + GUARDED)[:2] == (["fix"], ["fix"])
