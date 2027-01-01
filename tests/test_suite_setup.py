"""The test suite's own set-up: scripts/test_part.py splits the test files over several machines without losing one, the ready-made repository
of the `repo` fixture is the one its git commands would build, and the tool run from compiled code answers like the script."""
import importlib.util
import re
import subprocess
import sys

import pytest

import conftest
from conftest import ROOT, SCRIPT, GitRepo

PART = ROOT / "scripts" / "test_part.py"
spec = importlib.util.spec_from_file_location("test_part_script", PART)
part = importlib.util.module_from_spec(spec)
spec.loader.exec_module(part)


def printed(*args):
    proc = subprocess.run([sys.executable, str(PART), *args], capture_output=True, text=True)
    return proc.returncode, proc.stdout.split(), proc.stderr


@pytest.mark.parametrize("count", [1, 2, 3, 7])
def test_every_test_file_is_in_exactly_one_part(count):
    parts = [printed(f"{n}/{count}") for n in range(1, count + 1)]
    assert all(code == 0 and names for code, names, _err in parts)
    assert sorted(n for _code, names, _err in parts for n in names) == part.files()


def test_the_parts_hold_every_file_pytest_collects():
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", errors="replace").stdout
    collected = {line.split("::")[0] for line in out.splitlines() if "::" in line}
    assert len(collected) > 100 and collected <= set(part.files())


def test_the_parts_are_even_and_a_slow_file_counts_with_its_time():
    parts = part.split({f"f{i}": 1 + i % 7 for i in range(60)} | {"slow": 60}, 3)
    totals = [sum(60 if n == "slow" else 1 + int(n[1:]) % 7 for n in names) for names in parts]
    assert max(totals) - min(totals) <= 7
    assert set(part.SLOW) <= {n.rsplit("/", 1)[-1] for n in part.files()}          # a renamed file: correct the table


@pytest.mark.parametrize("bad", [[], [""], ["0/3"], ["4/3"], ["1/0"], ["1"], ["a/b"], ["1/3/3"], ["-1/3"], [" 1/3"], ["1/3", "2/3"]])
def test_a_part_that_does_not_exist_is_an_error(bad):
    code, names, err = printed(*bad)
    assert code == 2 and not names and "usage" in err


def snapshot(r) -> dict:
    """What a test can see of a repository: its files, its configuration, its history and its state."""
    git_dir = r.path / ".git"
    config = sorted(r.git("config", "--local", "--list").stdout.splitlines())
    return {"config": config, "branch": r.git("symbolic-ref", "HEAD").stdout, "status": r.git("status", "--porcelain").stdout,
            "log": r.git("log", "--format=%an %ae %s").stdout, "tree": r.git("ls-tree", "-r", "HEAD").stdout, "index": r.git("ls-files", "--stage").stdout,
            "files": sorted(p.relative_to(r.path).as_posix() for p in r.path.rglob("*") if p.relative_to(r.path).parts[:2] != (".git", "objects")),
            "hooks": sorted((p.name, p.stat().st_mode) for p in (git_dir / "hooks").iterdir())}


def test_the_ready_made_repository_is_the_one_the_git_commands_build(repo, tmp_path):
    (tmp_path / "built").mkdir()
    built = GitRepo(tmp_path / "built", tmp_path / "cache", ready=False)
    built.write("README.md", "# demo\n")
    built.commit("init")
    assert snapshot(repo) == snapshot(built)
    now = "PYTEST_CURRENT_TEST"          # pytest changes it between the set-up and the call
    assert {k: v for k, v in repo.env.items() if k != now} == {k: v for k, v in built.env.items() if k != now}


def test_git_leaves_no_background_work_in_the_ready_made_repository(repo, tmp_path, monkeypatch):
    """After a commit git starts `git maintenance` (older: `git gc`), which works on in the background and takes a lock file away: a copy made
    at that moment fails with "No such file"."""
    def started(trace):
        return [line for line in trace.read_text(encoding="utf-8", errors="replace").splitlines() if re.search(r"maintenance run|gc --auto", line)]

    ordinary, ready = tmp_path / "ordinary.trace", tmp_path / "ready.trace"
    repo.write("a.txt", "a\n")
    repo.git("add", "-A")
    repo.git("commit", "-qm", "a", env={"GIT_TRACE": str(ordinary)})
    assert started(ordinary), "git no longer does this: the test proves nothing"
    monkeypatch.setitem(conftest._made, "folder", tmp_path)
    monkeypatch.delitem(conftest._made, "init", raising=False)
    monkeypatch.setenv("GIT_TRACE", str(ready))
    assert (conftest.ready_repo("init") / ".git").is_dir()
    assert "commit" in ready.read_text(encoding="utf-8", errors="replace") and started(ready) == []


def test_two_repositories_share_nothing(repo, tmp_path):
    (tmp_path / "second").mkdir()
    second = GitRepo(tmp_path / "second", tmp_path / "cache")
    repo.git("config", "user.name", "Changed")
    repo.write(".git/hooks/pre-commit", "#!/bin/sh\n")
    repo.write("new.txt", "x\n")
    repo.commit("only here")
    assert second.git("config", "user.name").stdout == "Dev\n" and not (second.path / ".git" / "hooks" / "pre-commit").exists()
    (tmp_path / "third").mkdir()
    third = GitRepo(tmp_path / "third", tmp_path / "cache")
    assert third.git("config", "user.name").stdout == "Dev\n" and third.git("rev-parse", "-q", "--verify", "HEAD", check=False).returncode != 0


def answers(repo) -> list:
    got = []
    for args in (["--version"], ["check", "--staged", "--offline", "--format", "json"], ["doctor"], ["check", "--no-such-option"], ["explain", "security.eval"]):
        proc = repo.run(*args)
        got.append((args, proc.returncode, re.sub(r"\d+(\.\d+)?( ?m?s\b|(?=,?\n))", "N", proc.stdout), proc.stderr))
    return got


def test_compiled_code_answers_like_the_script(repo, monkeypatch):
    repo.write("app/calc.py", "def run(text):\n    return eval(text)\n")
    repo.add()
    monkeypatch.setattr(conftest, "FROM_SOURCE", True)
    assert conftest.tool_command() == [sys.executable, str(SCRIPT)]
    source = answers(repo)
    monkeypatch.setattr(conftest, "FROM_SOURCE", False)
    assert conftest.tool_command()[1] == "-c"
    assert answers(repo) == source and '"security.eval"' in source[1][2]


def test_compiled_code_shows_the_line_of_the_script_in_a_traceback(repo, monkeypatch):
    # `__file__`, sys.argv and sys.path are those of a script run, so a traceback and every path the tool derives are the same
    monkeypatch.setattr(conftest, "FROM_SOURCE", False)
    probe = conftest.tool_command()
    out = subprocess.run([*probe[:2], probe[2].replace("exec(", "print(__file__, sys.argv[1:], sys.path[0]);(lambda *a: None)("), *probe[3:], "a", "b c"],
                         cwd=repo.path, capture_output=True, text=True, check=True).stdout.strip()
    assert out == f"{SCRIPT} ['a', 'b c'] {SCRIPT.parent}"


@pytest.mark.serial          # checks the rule for tests with this marker; it measures nothing itself
def test_a_timing_test_always_starts_the_script_itself():
    assert conftest.tool_command() == [sys.executable, str(SCRIPT)]
