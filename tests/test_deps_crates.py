"""Rust: Cargo.toml dependencies against the crates.io index (fixtures only; experimental, off until `[deps] ecosystems` names it)."""
import json
import urllib.error

import pytest
from conftest import aigate, find

AGENT = {"AIGATE_PROVENANCE": "agent"}
ON = '[deps]\necosystems = ["pypi", "npm", "go", "crates"]\n'
BASE = '[package]\nname = "app"\nversion = "0.1.0"\nedition = "2021"\n\n[dependencies]\nserde = "1.0"\n'
OLD, NEW = "2019-01-01T00:00:00Z", "2026-10-30T00:00:00Z"
CRATES = {
    "serde": {"created": OLD, "latest": "1.0.200", "versions": {"1.0.100": OLD, "1.0.200": "2024-05-01T00:00:00Z"}},
    "tokio-util": {"created": OLD, "latest": "0.7.10", "versions": {"0.6.0": OLD, "0.7.10": "2024-01-01T00:00:00Z"}},
    "serde_json": {"created": OLD, "latest": "1.0.140", "versions": {"1.0.140": "2024-05-01T00:00:00Z"}},
    "time": {"created": OLD, "latest": "0.3.36", "versions": {"0.1.43": OLD, "0.2.23": OLD, "0.3.36": "2024-05-01T00:00:00Z"},
             "vulns": {"0.1.43": ["RUSTSEC-2020-0071"]}, "fixed": {"0.1.43": "0.2.23"}},
    "smallvec": {"created": OLD, "latest": "1.13.2", "versions": {"1.6.0": OLD, "1.13.2": "2024-05-01T00:00:00Z"}, "yanked": ["1.6.0"]},
    "brand-new": {"created": NEW, "latest": "0.1.0", "versions": {"0.1.0": NEW}},
    "fresh": {"created": OLD, "latest": "2.1.0", "versions": {"2.0.0": OLD, "2.1.0": NEW}},
    "serdee": {"created": "2026-06-01T00:00:00Z", "latest": "0.1.0", "versions": {"0.1.0": "2026-06-01T00:00:00Z"}},
    "serde2": {"created": OLD, "latest": "0.1.0", "versions": {"0.1.0": OLD}},
    "flaky": "unknown",
}


@pytest.fixture
def crate(repo, tmp_path):
    """crate(text, ...): stage Cargo.toml in a repository that switched the Rust checks on, and return the report."""
    fixture = tmp_path / "crates_fixture.json"
    fixture.write_text(json.dumps({"crates": CRATES}), encoding="utf-8")
    repo.env["AIGATE_REGISTRY_FIXTURE"] = str(fixture)
    repo.write(".aigate/lite.toml", ON)
    repo.write("Cargo.toml", BASE)
    repo.commit("base")

    def run(added, *, env=None, extra=None, text=None):
        repo.write("Cargo.toml", text if text is not None else BASE + added)
        for path, body in (extra or {}).items():
            repo.write(path, body)
        repo.add()
        return repo.check(env=env)
    run.repo = repo
    return run


def deps(res):
    return sorted((f["rule"], f["line"], f["action"]) for f in res["findings"] if f["rule"].startswith("deps."))


def text_of(res, rule):
    return " | ".join(f["message"] for f in find(res, rule))


# ------------------------------------------------------------------------------------------------ the outage comes first

def test_a_lookup_that_fails_is_unverified_and_never_does_not_exist(crate):
    res = crate('flaky = "1"\n')
    assert deps(res) == [("deps.unverified", 8, "warn")] and "crates.io" in text_of(res, "deps.unverified")


@pytest.mark.parametrize("error", [urllib.error.HTTPError("u", 500, "x", {}, None), urllib.error.HTTPError("u", 403, "x", {}, None),
                                   urllib.error.URLError("down"), TimeoutError()])
def test_an_error_of_the_index_is_an_unknown_answer(monkeypatch, error):
    reg = aigate.Registry(use_cache=False)

    def fail(*a, **k):
        raise error
    monkeypatch.setattr(reg, "_http", fail)
    assert reg.info("crates", "serde") is None and reg.failures == 1


@pytest.mark.parametrize("raw", [b"", b"<html>", b'{"name":"serde"}\n', b"[]\n", b'{"name":"serde","vers":3}\n'])
def test_an_answer_that_is_not_an_index_file_is_an_unknown_answer(monkeypatch, raw):
    reg = aigate.Registry(use_cache=False)
    monkeypatch.setattr(reg, "_http", lambda *a, **k: (200, raw))
    assert reg.info("crates", "serde") is None


def test_offline_asks_nothing(crate, monkeypatch):
    reg = aigate.Registry(offline=True, use_cache=False)
    monkeypatch.setattr(reg, "_http", lambda *a, **k: pytest.fail("network"))
    assert reg.info("crates", "serde") is None


# ------------------------------------------------------------------------------------------------ the index

@pytest.mark.parametrize("name, path", [("a", "1/a"), ("cc", "2/cc"), ("log", "3/l/log"), ("serde", "se/rd/serde"),
                                        ("Inflector", "in/fl/inflector"), ("tokio-util", "to/ki/tokio-util")])
def test_the_index_path(name, path):
    assert aigate.crate_url(name) == "https://index.crates.io/" + path


def test_an_index_file_is_read(monkeypatch):
    rows = [{"name": "x", "vers": "0.1.0", "yanked": False, "pubtime": OLD}, {"name": "x", "vers": "0.2.0", "yanked": True},
            {"name": "x", "vers": "0.10.0", "yanked": False, "pubtime": "2024-01-01T00:00:00Z"}, {"name": "x", "vers": "0.11.0-rc.1", "yanked": False}]
    reg = aigate.Registry(use_cache=False)
    asked = []
    monkeypatch.setattr(reg, "_http", lambda url, **k: asked.append(url) or (200, "\n".join(map(json.dumps, rows)).encode()))
    info = reg.info("crates", "x")
    assert info["latest"] == "0.10.0" and info["yanked"] == ["0.2.0"] and info["created"] == OLD
    assert list(info["versions"]) == ["0.1.0", "0.2.0", "0.10.0", "0.11.0-rc.1"] and asked == ["https://index.crates.io/1/x"]


def test_a_missing_index_file_means_the_crate_does_not_exist(monkeypatch):
    reg = aigate.Registry(use_cache=False)
    monkeypatch.setattr(reg, "_http", lambda *a, **k: (404, b""))
    assert reg.info("crates", "nope") == aigate.MISSING


@pytest.mark.parametrize("name", ["../../x", "a/b", "a?b", "", "é", "a" * 65, "1abc"])
def test_a_name_that_no_crate_can_have_is_never_sent(monkeypatch, name):
    reg = aigate.Registry(use_cache=False)
    monkeypatch.setattr(reg, "_http", lambda *a, **k: pytest.fail("network"))
    assert reg.info("crates", name) == aigate.MISSING


# ------------------------------------------------------------------------------------------------ findings

def test_a_crate_that_exists_gives_no_finding(crate):
    assert deps(crate('tokio-util = { version = "0.7", features = ["codec"] }\nserde_json = "1"\n')) == []


def test_an_invented_crate_is_reported(crate):
    res = crate('tokio-utils-async = "0.3"\n')
    assert deps(res) == [("deps.hallucinated", 8, "fix")] and "does not exist on crates.io" in text_of(res, "deps.hallucinated")


def test_an_invented_name_close_to_a_popular_crate_names_it(crate):
    assert "did you mean 'tokio-util'?" in text_of(crate('tokio-utils = "0.7"\n'), "deps.hallucinated")


def test_a_dash_for_an_underscore_is_another_name(crate):
    assert "did you mean 'serde_json'?" in text_of(crate('serde-json = "1"\n'), "deps.hallucinated")


def test_a_version_that_was_never_published_is_reported(crate):
    for spec in ("9", "=1.0.999", ">=3, <4", "~2.1"):
        res = crate(f'serde_json = "{spec}"\n')
        assert deps(res) == [("deps.hallucinated", 8, "fix")], spec
        assert "no version" in text_of(res, "deps.hallucinated")


def test_a_near_miss_is_reported_only_for_a_young_crate(crate):
    assert ("deps.typosquat", 8, "warn") in deps(crate('serdee = "0.1"\n'))
    assert deps(crate('serde2 = "0.1"\n')) == []


def test_a_vulnerable_pin_is_reported_with_the_fix_and_a_fixed_one_is_not(crate):
    res = crate('time = "=0.1.43"\n')
    assert deps(res) == [("deps.vulnerable", 8, "fix")]
    assert "RUSTSEC-2020-0071" in text_of(res, "deps.vulnerable") and "fixed in 0.2.23" in text_of(res, "deps.vulnerable")
    assert deps(crate('time = "=0.3.36"\n')) == []


def test_the_locked_version_decides_for_a_range(crate):
    lock = 'version = 4\n\n[[package]]\nname = "time"\nversion = "0.1.43"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\n'
    assert deps(crate('time = "0.1"\n')) == []
    assert deps(crate('time = "0.1"\n', extra={"Cargo.lock": lock})) == [("deps.vulnerable", 8, "fix")]


def test_yanked_new_and_fresh_releases(crate):
    assert deps(crate('smallvec = "=1.6.0"\n')) == [("deps.deprecated", 8, "fix")]
    assert deps(crate('smallvec = "~1.6"\n')) == [("deps.deprecated", 8, "fix")]
    assert "deps.new_package" in {r for r, _, _ in deps(crate('brand-new = "0.1"\n'))}
    assert deps(crate('fresh = "=2.1.0"\n')) == [("deps.version_cooldown", 8, "fix")]
    assert deps(crate('fresh = "2"\n')) == [("deps.version_cooldown", 8, "pass")]            # a range: information for a person
    assert ("deps.version_cooldown", 8, "warn") in deps(crate.repo.check(env=AGENT))
    assert deps(crate('fresh = "=2.0.0"\n')) == []


def test_the_message_names_the_locked_version_that_was_yanked(crate):
    lock = 'version = 4\r\n\r\n[[package]]\r\nname = "smallvec"\r\nversion = "1.6.0"\r\n'
    res = crate('smallvec = "1"\n', extra={"Cargo.lock": lock})
    assert "crate smallvec 1.6.0 was yanked" in text_of(res, "deps.deprecated")


def test_an_unchanged_requirement_is_not_looked_at(crate):
    assert deps(crate("", text=BASE.replace('serde = "1.0"', 'serde = "1.0"   # json') + "\n[features]\nx = []\n")) == []


# ------------------------------------------------------------------------------------------------ the manifest

def test_every_table_of_the_manifest_is_read(crate):
    tables = ["dev-dependencies", "build-dependencies", "target.'cfg(unix)'.dependencies", "target.x86_64-pc-windows-msvc.dev-dependencies",
              "workspace.dependencies"]
    res = crate("".join(f'\n[{t}]\nnope-{i} = "1"\n' for i, t in enumerate(tables)))
    assert [r for r, _, _ in deps(res)] == ["deps.hallucinated"] * 5


def test_a_table_per_dependency_and_a_renamed_crate(crate):
    res = crate('\n[dependencies.json]\npackage = "not-a-crate"\nversion = "1"\n')
    assert [r for r, _, _ in deps(res)] == ["deps.hallucinated"] and "not-a-crate" in text_of(res, "deps.hallucinated")
    assert deps(crate('json = { package = "serde_json", version = "1" }\n')) == []


def test_a_workspace_member_inherits_and_is_judged_in_the_root(crate):
    member = '[package]\nname = "m"\nversion = "0.1.0"\n\n[dependencies]\nnope = { workspace = true }\nalso.workspace = true\n'
    res = crate('\n[workspace.dependencies]\nnope = "1"\nalso = "1"\n', extra={"m/Cargo.toml": member})
    assert [(f["path"], f["rule"]) for f in res["findings"] if f["rule"].startswith("deps.")] == [("Cargo.toml", "deps.hallucinated")] * 2


def test_git_and_path_sources(crate):
    assert deps(crate('x = { git = "https://github.com/a/x" }\n')) == [("deps.untrusted_source", 8, "fix")]
    assert [r for r, _, _ in deps(crate('\n[patch.crates-io]\nserde = { git = "https://github.com/a/serde" }\n'))] == ["deps.untrusted_source"]
    assert deps(crate('core = { path = "crates/core", version = "0.1" }\n')) == []
    assert [r for r, _, _ in deps(crate('core = { path = "../elsewhere" }\n'))] == ["deps.local_source"]


def test_a_crate_of_another_registry_or_a_private_name_is_never_looked_up(crate, monkeypatch):
    assert deps(crate('inhouse = { version = "1", registry = "acme" }\n')) == []
    crate.repo.write(".aigate/lite.toml", ON + 'private = ["acme-*"]\n')
    crate.repo.commit("config")
    assert deps(crate('acme-core = "1"\nalias = { package = "acme-auth", version = "2" }\n')) == []


def test_a_private_name_reaches_no_lookup_function():
    asked = []

    class Reg:
        def __getattr__(self, name):
            return lambda *a: asked.append((name, a))
    cfg = {"deps": {**aigate.DEFAULT_CONFIG["deps"], "private": ["acme-*"]}}
    found, wanted = aigate.cargo_requirements(BASE + 'acme-core = "1"\nserde_json = "1"\n', BASE, "Cargo.toml", {8, 9}, cfg["deps"])
    assert found == [] and [d.name for d, _ in wanted] == ["serde_json"] and asked == []


def test_a_manifest_that_cannot_be_read_is_said_so(crate):
    assert deps(crate("[dependencies\n")) == [("deps.unverified", None, "warn")]
    for text in ("dependencies = 3\n", "[dependencies]\nx = 3\n", "[target]\nx = 1\n", "[workspace]\ndependencies = []\n", "\ufeff" + BASE):
        assert "gate.error" not in {f["rule"] for f in crate("", text=text)["findings"]}, text


# ------------------------------------------------------------------------------------------------ versions

@pytest.mark.parametrize("spec, yes, no", [
    ("1.2.3", "1.9.0", "2.0.0"), ("1.2.3", "1.2.3", "1.2.2"), ("0.2.3", "0.2.9", "0.3.0"), ("0.0.3", "0.0.3", "0.0.4"), ("0", "0.9.0", "1.0.0"),
    ("0.0", "0.0.7", "0.1.0"), ("^1.2", "1.3.0", "1.1.0"), ("~1.2.3", "1.2.9", "1.3.0"), ("~1", "1.9.0", "2.0.0"), ("1.*", "1.4.0", "2.0.0"),
    ("*", "7.0.0", None), ("=1.2", "1.2.7", "1.3.0"), ("=1.2.3", "1.2.3", "1.2.4"), (">=1.2, <1.5", "1.4.9", "1.5.0"), (">1.2.3", "1.2.4", "1.2.3"),
    ("<=2", "2.5.0", "3.0.0"), (">1", "2.0.0", "1.5.0"), ("", "3.0.0", None)])
def test_what_a_requirement_allows(spec, yes, no):
    assert aigate.cargo_allows(spec, yes) is True
    assert no is None or aigate.cargo_allows(spec, no) is False


@pytest.mark.parametrize("spec", ["latest", "1.x.y.z", ">= ", "1 || 2", "1.0.0-rc.1", "${v}"])
def test_a_requirement_that_cannot_be_judged_is_no_finding(crate, spec):
    assert aigate.cargo_allows(spec, "1.0.0") is None
    assert deps(crate(f'serde_json = "{spec}"\n')) == []


# ------------------------------------------------------------------------------------------------ switch, maturity, agent

def test_nothing_happens_until_the_ecosystem_is_switched_on(crate):
    crate.repo.write(".aigate/lite.toml", "")
    crate.repo.commit("config")
    assert deps(crate('tokio-utils-async = "0.3"\n[dependencies\n')) == []


@pytest.mark.parametrize("value", ['["pypi", "cargo"]', "3", '"npm"', "[3]"])
def test_a_bad_list_of_ecosystems_is_reported_and_the_default_applies(repo, value):
    repo.write(".aigate/lite.toml", f"[deps]\necosystems = {value}\n")
    repo.commit("config")
    repo.write("requirements.txt", "definitely-not-a-package-xyz\n")
    repo.add()
    res = repo.check()
    assert "deps.ecosystems" in " ".join(f["message"] for f in find(res, "gate.config_invalid"))
    assert find(res, "deps.hallucinated")


def test_an_ecosystem_left_out_of_the_list_is_not_checked(repo):
    repo.write(".aigate/lite.toml", '[deps]\necosystems = ["npm"]\n')
    repo.commit("config")
    repo.write("requirements.txt", "definitely-not-a-package-xyz\n")
    repo.add()
    assert find(repo.check(), "deps.hallucinated") == []


def test_the_findings_are_experimental_and_never_block_a_person(crate):
    crate.repo.write(".aigate/lite.toml", ON + '\n[rules]\n"deps.*" = "block"\n\n[paths]\nsensitive = ["Cargo.toml"]\n')
    crate.repo.commit("config")
    f, = find(crate('tokio-utils-async = "0.3"\n'), "deps.hallucinated")
    assert (f["action"], f["maturity"]) == ("fix", "experimental")


def test_the_same_rule_stays_stable_for_the_other_ecosystems(repo):
    repo.write("requirements.txt", "definitely-not-a-package-xyz\n")
    repo.add()
    f, = find(repo.check(), "deps.hallucinated")
    assert (f["action"], f["maturity"]) == ("block", "stable")


def test_experimental_false_hides_them_from_a_person_and_not_from_an_agent(crate):
    crate.repo.write(".aigate/lite.toml", ON + "\n[gate]\nexperimental = false\n")
    crate.repo.commit("config")
    assert deps(crate('tokio-utils-async = "0.3"\n')) == []
    assert [r for r, _, _ in deps(crate.repo.check(env=AGENT))] == ["deps.hallucinated"]


def test_an_agent_is_never_softer(crate):
    rank = aigate.ACTION_RANK
    lines = ['tokio-utils-async = "0.3"\n', 'time = "=0.1.43"\n', 'smallvec = "=1.6.0"\n', 'fresh = "2"\n', 'serdee = "0.1"\n', 'flaky = "1"\n',
             'x = { git = "https://github.com/a/x" }\n', 'core = { path = "../elsewhere" }\n', 'serde_json = "9"\n', 'brand-new = "0.1"\n']
    for line in lines:
        person = {(f["rule"], f["line"]): rank[f["action"]] for f in crate(line)["findings"] if f["rule"].startswith("deps.")}
        agent = {(f["rule"], f["line"]): rank[f["action"]] for f in crate.repo.check(env=AGENT)["findings"]}
        assert person and all(agent.get(k, 0) >= v for k, v in person.items()), line
