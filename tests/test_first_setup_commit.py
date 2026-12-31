"""The commit that adds exactly what `aigate-lite setup` wrote has nothing for a person to review; every other change to the gate's own
files is reported as before, and an AI agent's always is."""
import hashlib

import pytest

from conftest import ROOT, aigate

RULE = "gate.config_changed"
AGENT = {"CLAUDECODE": "1"}
VENDORED = {".aigate/NOTICE", ".aigate/aigate_lite.py", ".aigate/lite.toml"}


@pytest.fixture
def fresh(repo):
    repo.write("app/main.py", "def run():\n    return 1\n")
    repo.write("tests/test_main.py", "from app.main import run\n\n\ndef test_run():\n    assert run() == 1\n")
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "1"\n[tool.pytest.ini_options]\n')
    repo.commit("base")
    return repo


def setup(repo, *args):
    proc = repo.run("setup", *args)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    repo.add()


def warned(repo, *args):
    rep = repo.check(*(args or ("--staged",)), "--offline")
    return {f["path"] for f in rep["findings"] if f["rule"] == RULE and not f.get("allowed")}


@pytest.mark.parametrize("preset", sorted(aigate.PRESETS))
def test_a_person_commits_what_setup_wrote_without_a_finding(fresh, preset):
    setup(fresh, "--preset", preset)
    assert set(fresh.git("diff", "--cached", "--name-only").stdout.split()) == VENDORED
    assert warned(fresh) == set()


def test_the_config_alone_is_quiet_too(fresh):
    setup(fresh)
    fresh.git("reset", "-q", "--", ".aigate/NOTICE", ".aigate/aigate_lite.py")
    assert warned(fresh) == set()


def test_the_very_first_commit_of_a_repository_is_quiet(repo):
    repo.git("update-ref", "-d", "HEAD")
    repo.write("a.py", "x = 1\n")
    setup(repo)
    assert warned(repo) == set()


def test_a_detected_private_registry_is_part_of_what_setup_writes(fresh):
    fresh.write(".npmrc", "@acme:registry=https://npm.acme.example/\n")
    fresh.write("package.json", '{"name": "x", "version": "1.0.0"}\n')
    fresh.commit("npm")
    setup(fresh)
    assert "[deps]" in (fresh.path / ".aigate/lite.toml").read_text(encoding="utf-8")
    assert warned(fresh) == set()


def test_an_agent_is_told_as_before(fresh):
    setup(fresh)
    rep = fresh.check("--staged", "--offline", env=AGENT)
    assert {f["path"] for f in rep["findings"] if f["rule"] == "scope.forbidden_path"} == VENDORED and rep["verdict"] == "block"


def test_only_the_action_for_a_person_is_softened(fresh):
    setup(fresh)
    repo = aigate.Repo.discover(str(fresh.path))
    cfg = aigate.load_config(repo, "worktree")
    cfg["paths"]["forbidden_for_agents"] = []                                       # an agent that may change these files
    changes = aigate.collect_changes(repo, "HEAD", None)
    for who in ("agent", "human"):
        ctx = aigate.Context(repo, cfg, changes, mode="staged", base="HEAD", head=None, provenance=(who, "test"), registry=None)
        found = [f for f in aigate.check_paths(ctx) if f.rule == RULE]
        assert {f.path for f in found} == VENDORED and {(f.action, f.human) for f in found} == {("warn", "off")}
        kept = aigate.apply_policy(found, ctx, {})
        assert [f.action for f in kept] == (["warn"] * 3 if who == "agent" else [])


@pytest.mark.parametrize("change", [
    lambda t: t + '[rules]\n"secrets.*" = "off"\n',
    lambda t: t.replace('preset = "balanced"', 'preset = "custom"'),
    lambda t: t.replace("version = 1", "version = 1\n"),
    lambda t: t + "# a note\n",
    lambda t: t.replace("# [[commands]]", "[[commands]]").replace("# name", "name").replace("# run", "run"),
])
def test_an_edited_config_is_reported(fresh, change):
    setup(fresh)
    path = fresh.path / ".aigate/lite.toml"
    old = path.read_text(encoding="utf-8")
    new = change(old)
    assert new != old
    path.write_text(new, encoding="utf-8", newline="\n")
    fresh.add()
    assert warned(fresh) == {".aigate/lite.toml"}


def test_a_first_config_written_by_hand_is_reported(fresh):
    fresh.write(".aigate/lite.toml", '[rules]\n"secrets.*" = "off"\n')
    fresh.add()
    assert warned(fresh) == {".aigate/lite.toml"}


def test_a_changed_gate_or_notice_is_reported(fresh):
    setup(fresh)
    for name in ("aigate_lite.py", "NOTICE"):
        with open(fresh.path / ".aigate" / name, "ab") as fh:
            fh.write(b"\n# one more line\n")
    fresh.add()
    assert warned(fresh) == {".aigate/aigate_lite.py", ".aigate/NOTICE"}


def test_a_gate_no_person_approved_here_is_reported(fresh):
    fresh.write(".aigate/aigate_lite.py", (ROOT / "aigate_lite.py").read_text(encoding="utf-8"))
    fresh.add()
    assert warned(fresh) == {".aigate/aigate_lite.py"}


def test_other_new_files_next_to_the_config_are_reported(fresh):
    setup(fresh)
    others = {".aigate/baseline.json": '{"version": 1, "entries": []}\n', ".aigate/extra.py": "x = 1\n",
              ".pre-commit-config.yaml": "repos: []\n", ".github/workflows/ci.yml": "on: push\n"}
    for rel, text in others.items():
        fresh.write(rel, text)
    fresh.add()
    assert warned(fresh) == set(others)


def test_once_a_config_is_committed_every_change_is_reported(fresh):
    setup(fresh)
    fresh.commit("setup")
    path = fresh.path / ".aigate/lite.toml"
    path.write_text(path.read_text(encoding="utf-8").replace("balanced", "relaxed", 1), encoding="utf-8", newline="\n")
    fresh.add()
    assert warned(fresh) == {".aigate/lite.toml"}
    fresh.git("rm", "-q", "--cached", ".aigate/NOTICE")
    assert ".aigate/NOTICE" in warned(fresh)


def test_a_range_is_unchanged(fresh):
    setup(fresh)
    fresh.commit("setup")
    assert warned(fresh, "--range", "HEAD~1..HEAD") == VENDORED


def test_a_link_in_place_of_the_config_is_reported(fresh):
    setup(fresh)
    blob = fresh.git("hash-object", "-w", "--no-filters", ".aigate/lite.toml").stdout.strip()
    fresh.git("update-index", "--cacheinfo", f"120000,{blob},.aigate/lite.toml")
    assert ".aigate/lite.toml" in warned(fresh)


def test_the_notice_the_check_knows_is_the_one_in_this_repository():
    data = (ROOT / "NOTICE").read_bytes().replace(b"\r\n", b"\n")
    assert aigate.NOTICE_SHA256 == hashlib.sha256(data).hexdigest()
