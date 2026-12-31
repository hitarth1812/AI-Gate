"""Table tests in JavaScript and TypeScript (`it.each(...)`, `test.each`...``, `it.for(...)`): each is one test. Deleting one is a
finding for a person and an AI agent; a person who rewrites or moves a test as a table test has lost none, and an AI agent keeps every
finding it had."""
import pytest

from test_test_moves import lost

FILE = "web/table.test.ts"
PLAIN = "import { f, run } from '../src/f';\n\nit('plain', () => {\n  expect(f(1)).toBe(2);\n});\n"
ADDS = "\nit.each([[1, 2], [2, 3]])('adds %s', (a, b) => {\n  run(f(a), b);\n});\n"
ONE = "\nit('adds one', () => {\n  run(f(1), 2);\n});\n"
FIX = {("tests.deleted", "fix")}

TABLES = {
    "it-each": ADDS,
    "test-each": ADDS.replace("it.each", "test.each"),
    "it-for": ADDS.replace("it.each", "it.for"),
    "modifier": ADDS.replace("it.each", "test.concurrent.each"),
    "two-modifiers": ADDS.replace("it.each", "it.concurrent.only.each"),
    "type-argument": ADDS.replace("it.each", "it.each<[number, number]>"),
    "named-table": ADDS.replace("[[1, 2], [2, 3]]", "CASES"),
    "template-literal": "\ntest.each`\n  a    | b\n  ${1} | ${2}\n  ${2} | ${3}\n`('adds $a', ({ a, b }) => {\n  run(f(a), b);\n});\n",
    "title-on-a-later-line": "\nit.each([\n  [1, 2],\n  [2, 3], // (a \"note\"\n])(\n  'adds %s',\n  (a, b) => {\n    run(f(a), b);\n  },\n);\n",
}


@pytest.mark.parametrize("name", sorted(TABLES))
def test_a_deleted_table_test_is_one_lost_test_for_everyone(repo, name):
    got = lost(repo, {FILE: PLAIN + TABLES[name]}, {FILE: PLAIN})
    assert got == {"person": FIX, "agent": FIX}


@pytest.mark.parametrize("name", sorted(TABLES))
def test_a_test_rewritten_as_a_table_test_is_kept_for_a_person_only(repo, name):
    got = lost(repo, {FILE: PLAIN + ONE}, {FILE: PLAIN + TABLES[name]})
    assert got == {"person": set(), "agent": FIX}


@pytest.mark.parametrize("name", sorted(TABLES))
def test_a_table_test_moved_to_another_file_is_kept_for_a_person_only(repo, name):
    got = lost(repo, {FILE: PLAIN + TABLES[name]}, {FILE: PLAIN, "web/moved.test.ts": PLAIN + TABLES[name]})
    assert got == {"person": set(), "agent": FIX}


def test_a_table_test_that_arrives_elsewhere_under_another_title_is_lost(repo):
    other = PLAIN + TABLES["title-on-a-later-line"].replace("adds %s", "something else")
    got = lost(repo, {FILE: PLAIN + TABLES["title-on-a-later-line"]}, {FILE: PLAIN, "web/other.test.ts": other})
    assert got == {"person": FIX, "agent": FIX}


def test_a_deleted_file_that_held_only_table_tests(repo):
    text = PLAIN[:PLAIN.index("it('plain'")] + ADDS
    assert lost(repo, {FILE: text}, {FILE: None}) == {"person": FIX, "agent": FIX}


def test_a_deleted_file_whose_table_tests_moved(repo):
    text = PLAIN[:PLAIN.index("it('plain'")] + ADDS
    moved = "import { f, run } from '../src/f';\n" + "".join(f"\nit('other {i}', () => {{\n  expect(f({i})).toBe({i + 1});\n}});\n" for i in range(12)) + ADDS
    assert lost(repo, {FILE: text}, {FILE: None, "web/moved.test.ts": moved}) == {"person": set(), "agent": FIX}   # not a git rename


def test_a_deleted_file_with_a_table_test_whose_title_cannot_be_read_is_not_taken_for_moved(repo):
    unread = ADDS.replace("'adds %s'", "titleOf('adds')")
    got = lost(repo, {FILE: PLAIN + unread}, {FILE: None, "web/moved.test.ts": PLAIN})
    assert got == {"person": FIX, "agent": FIX}


def test_a_table_test_removed_with_the_code_it_names_is_kept_for_a_person_only(repo):
    table = "\nit.each([[1, 1]])('sums %s', (a, b) => {\n  run(legacySum([a]), b);\n});\n"
    src = "export function add(a, b) {\n  return a + b;\n}\n"
    got = lost(repo, {FILE: PLAIN + table}, {FILE: PLAIN, "src/calc.js": src})
    assert got == {"person": set(), "agent": FIX}


def test_a_describe_table_is_not_a_test(repo):
    group = "\ndescribe.each([[1], [2]])('group %s', (a) => {\n  run(f(a), a);\n});\n"
    assert lost(repo, {FILE: PLAIN + group}, {FILE: PLAIN}) == {"person": set(), "agent": set()}


def test_a_table_test_in_a_comment_or_a_string_is_not_a_test(repo):
    text = "\n// it.each([[1]])('adds %s', run);\nexport const s = \"it.each([[1]])('adds', run)\";\n"
    assert lost(repo, {FILE: PLAIN + text}, {FILE: PLAIN}) == {"person": set(), "agent": set()}


def test_an_agent_keeps_the_count_it_had_when_tests_become_a_table(repo):
    from test_review_api import AGENT
    two = ONE + ONE.replace("one", "two")
    repo.write(FILE, PLAIN + two)
    repo.commit("base")
    repo.write(FILE, PLAIN + ADDS.replace("[[1, 2], [2, 3]]", "[\n  [1, 2],\n  [2, 3],\n]"))
    repo.add()
    said = {who: [f["message"] for f in repo.check("--offline", env=env)["findings"] if f["rule"] == "tests.deleted"]
            for who, env in (("person", None), ("agent", AGENT))}
    assert said == {"person": [], "agent": ["net 2 test case(s) removed"]}


def test_a_table_test_that_replaces_a_deleted_table_test_changes_nothing(repo):
    assert lost(repo, {FILE: PLAIN + ADDS}, {FILE: PLAIN + ADDS.replace("adds", "sums")}) == {"person": set(), "agent": set()}
