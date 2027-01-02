"""A removed test that names code which is gone is no lost test for a person. What `git grep` is asked, and how its answer is read."""
import pytest

READS = "export function capture(dir) {\n  return process.env.APP_CAPTURE_DIR || dir;\n}\n"
OTHER = "export const where = () => process.env.APP_CAPTURE_DIR;\n"
TESTS = ("import { capture } from '../src/a';\n\nit('keeps', () => {\n  expect(capture('a')).toBe('a');\n});\n\n"
         "it('captures', () => {\n  process.env.APP_CAPTURE_DIR = '/x';\n  expect(capture('a')).toBe('/x');\n});\n")
GIT_SETTINGS = {"plain": {}, "line-numbers": {"grep.lineNumber": "true"}, "columns": {"grep.column": "true"}, "colours": {"color.ui": "always"},
                "colours-of-grep": {"color.grep": "always"}, "another-regex-kind": {"grep.patternType": "perl"}, "full-names": {"grep.fullName": "true"}}


def lost(repo, used_elsewhere, settings=None, **env):
    repo.write("src/a.js", READS)
    if used_elsewhere:
        repo.write("src/b.js", OTHER)
    repo.write("web/a.test.js", TESTS)
    repo.commit("base")
    for key, value in (settings or {}).items():
        repo.git("config", key, value)
    repo.write("src/a.js", READS.replace("process.env.APP_CAPTURE_DIR || ", ""))
    repo.write("web/a.test.js", TESTS[:TESTS.index("\nit('captures'")])
    repo.add()
    found = repo.check("--offline", env=env or None)["findings"]
    assert not [f for f in found if f["rule"] == "gate.error"]
    return [f["action"] for f in found if f["rule"] == "tests.deleted"]


@pytest.mark.parametrize("name", sorted(GIT_SETTINGS))
def test_a_name_that_lives_on_elsewhere_is_not_gone_whatever_git_prints(repo, name):
    assert lost(repo, True, GIT_SETTINGS[name]) == ["fix"]


@pytest.mark.parametrize("name", sorted(GIT_SETTINGS))
def test_a_name_that_is_nowhere_any_more_is_gone_whatever_git_prints(repo, name):
    assert lost(repo, False, GIT_SETTINGS[name]) == []


def test_an_agent_has_lost_the_test_either_way(repo):
    assert lost(repo, False, AIGATE_AGENT="x") == ["fix"]
