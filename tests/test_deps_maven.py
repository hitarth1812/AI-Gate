"""Java and Kotlin: pom.xml, Gradle files and version catalogs against Maven Central (fixtures only; experimental, off until
`[deps] ecosystems` names it)."""
import json
import time
import urllib.error

import pytest
from conftest import aigate, find

AGENT = {"AIGATE_PROVENANCE": "agent"}
ON = '[deps]\necosystems = ["pypi", "npm", "go", "maven"]\n'
LOG4J = "org.apache.logging.log4j:log4j-core"
TABLE = {
    LOG4J: {"latest": "2.24.0", "versions": {"2.14.1": None, "2.24.0": None}, "vulns": {"2.14.1": ["GHSA-jfh8-c2jp-5v3q"]},
            "fixed": {"2.14.1": "2.15.0"}},
    "com.google.guava:guava": {"latest": "33.0.0-jre", "versions": {"33.0.0-jre": None}},
    "org.junit.jupiter:junit-jupiter": {"latest": "5.10.0", "versions": {"5.10.0": None}},
    "org.springframework.boot:spring-boot-starter-parent": {"latest": "3.3.0", "versions": {"3.3.0": None}},
    "com.gooogle.guava:guava": {"latest": "1.0", "versions": {"1.0": None}},
    "old.group:no-index:1.0": {"versions": {}},
    "com.flaky:lib": "unknown",
}


def pom(deps="", *, head="", props="", tail=""):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<project xmlns="http://maven.apache.org/POM/4.0.0">\n<modelVersion>4.0.0</modelVersion>\n'
            f"{head}<groupId>com.acme</groupId><artifactId>app</artifactId><version>1.0</version>\n<properties>{props}</properties>\n"
            f"<dependencies>\n{deps}</dependencies>\n{tail}</project>\n")


def dep(coordinate, extra=""):
    g, a, *v = coordinate.split(":")
    return (f"<dependency>\n<groupId>{g}</groupId>\n<artifactId>{a}</artifactId>\n" + (f"<version>{v[0]}</version>\n" if v else "")
            + extra + "</dependency>\n")


@pytest.fixture
def jvm(repo, tmp_path):
    fixture = tmp_path / "maven_fixture.json"
    fixture.write_text(json.dumps({"maven": TABLE}), encoding="utf-8")
    repo.env["AIGATE_REGISTRY_FIXTURE"] = str(fixture)
    repo.write(".aigate/lite.toml", ON)
    repo.commit("config")

    def run(files, *, env=None):
        for path, text in (files if isinstance(files, dict) else {"pom.xml": files}).items():
            repo.write(path, text)
        repo.add()
        return repo.check(env=env)
    run.repo = repo
    return run


def deps(res):
    return sorted((f["rule"], f["action"]) for f in res["findings"] if f["rule"].startswith("deps."))


def text_of(res, rule):
    return " | ".join(f["message"] for f in find(res, rule))


GONE = [("deps.hallucinated", "fix")]
UNSURE = [("deps.unverified", "warn")]
VULN = [("deps.vulnerable", "fix")]


# ------------------------------------------------------------------------------------------------ the outage comes first

def test_a_lookup_that_fails_is_unverified_and_never_does_not_exist(jvm):
    res = jvm(pom(dep("com.flaky:lib:1.0")))
    assert deps(res) == UNSURE and "Maven Central" in text_of(res, "deps.unverified")


@pytest.mark.parametrize("error", [urllib.error.HTTPError("u", 500, "x", {}, None), urllib.error.HTTPError("u", 403, "x", {}, None),
                                   urllib.error.HTTPError("u", 429, "x", {}, None), urllib.error.URLError("down"), TimeoutError()])
def test_an_error_of_central_is_an_unknown_answer(monkeypatch, error):
    reg = aigate.Registry(use_cache=False)

    def fail(*a, **k):
        raise error
    monkeypatch.setattr(reg, "_http", fail)
    assert reg.info("maven", LOG4J) is None and reg.exists("maven", LOG4J + ":1") is None


@pytest.mark.parametrize("raw", [b"", b"<html></html>", b"<metadata><versioning/></metadata>"])
def test_an_answer_without_versions_is_an_unknown_answer(monkeypatch, raw):
    reg = aigate.Registry(use_cache=False)
    monkeypatch.setattr(reg, "_http", lambda *a, **k: (200, raw))
    assert reg.info("maven", LOG4J) is None


def test_the_metadata_file_is_read(monkeypatch):
    reg, asked = aigate.Registry(use_cache=False), []
    raw = (b"<metadata><groupId>g</groupId><version>9</version><versioning><latest>3.0-beta</latest><release>2.0</release><versions>"
           b"<version>1.0</version><version>2.0</version></versions></versioning></metadata>")
    monkeypatch.setattr(reg, "_http", lambda url, **k: asked.append((url, k)) or (200, raw))
    info = reg.info("maven", LOG4J)
    assert list(info["versions"]) == ["1.0", "2.0"] and info["latest"] == "2.0"
    assert reg.exists("maven", LOG4J + ":2.0") is True
    base = "https://repo1.maven.org/maven2/org/apache/logging/log4j/log4j-core/"
    assert [u for u, _ in asked] == [base + "maven-metadata.xml", base + "2.0/log4j-core-2.0.pom"] and asked[1][1] == {"method": "HEAD"}


@pytest.mark.parametrize("name", ["../..:x", "a:b/c", "a:b?c", "a", "a:", "é:b", "a..b:c", "a:.."])
def test_a_coordinate_that_cannot_exist_is_never_sent(monkeypatch, name):
    reg = aigate.Registry(use_cache=False)
    monkeypatch.setattr(reg, "_http", lambda *a, **k: pytest.fail("network"))
    assert reg.info("maven", name) == aigate.MISSING


# ------------------------------------------------------------------------------------------------ pom.xml

def test_an_artifact_that_exists_gives_no_finding(jvm):
    assert deps(jvm(pom(dep("com.google.guava:guava:33.0.0-jre") + dep("org.junit.jupiter:junit-jupiter:5.10.0", "<scope>test</scope>\n")))) == []


def test_an_invented_artifact_is_reported_on_its_line(jvm):
    res = jvm(pom(dep("com.google.guava:guava:33.0.0-jre") + dep("com.google.guava:guava-streams-plus:1.0")))
    f, = find(res, "deps.hallucinated")
    assert (f["action"], f["line"], f["maturity"]) == ("fix", 14, "experimental") and "does not exist on Maven Central" in f["message"]


def test_a_version_that_was_never_published_is_reported(jvm):
    res = jvm(pom(dep(LOG4J + ":2.99.0")))
    assert deps(res) == GONE and "no version 2.99.0" in text_of(res, "deps.hallucinated")


def test_an_old_artifact_without_an_index_is_found_by_its_pom(jvm):
    assert deps(jvm(pom(dep("old.group:no-index:1.0")))) == []


def test_a_near_miss_of_a_popular_group_is_reported(jvm):
    res = jvm(pom(dep("com.gooogle.guava:guava:1.0")))
    assert deps(res) == [("deps.typosquat", "warn")] and "com.google.guava:guava" in text_of(res, "deps.typosquat")


def test_a_vulnerable_version_and_a_fixed_one(jvm):
    res = jvm(pom(dep(LOG4J + ":2.14.1")))
    assert deps(res) == VULN and "GHSA-jfh8-c2jp-5v3q; fixed in 2.15.0" in text_of(res, "deps.vulnerable")
    assert deps(jvm(pom(dep(LOG4J + ":2.24.0")))) == []


def test_a_property_gives_the_version_and_a_change_of_it_is_a_change_of_the_dependency(jvm):
    text = pom(dep(LOG4J + ":${log4j.version}"), props="<v>2.24.0</v><log4j.version>${v}</log4j.version>")
    assert deps(jvm(text)) == []
    jvm.repo.commit("base")
    assert deps(jvm(text.replace("<v>2.24.0</v>", "<v>2.14.1</v>"))) == VULN


def test_the_finding_is_on_the_dependency_and_not_on_a_property_with_its_name(jvm):
    res = jvm(pom(dep("com.google.guava:guava:33.0.0-jre") + dep(LOG4J + ":${log4j-core.version}"), props="<log4j-core.version>2.14.1</log4j-core.version>"))
    assert [f["line"] for f in find(res, "deps.vulnerable")] == [14]


def test_a_property_of_the_parent_in_the_repository(jvm):
    child = pom(dep(LOG4J + ":${log4j.version}"), head="<parent><groupId>com.acme</groupId><artifactId>root</artifactId><version>1</version></parent>")
    root = pom(props="<log4j.version>2.14.1</log4j.version>").replace("<artifactId>app<", "<artifactId>root<")
    assert deps(jvm({"pom.xml": root, "sub/pom.xml": child})) == VULN


def test_a_property_loop_and_an_unknown_property_are_no_finding(jvm):
    assert deps(jvm(pom(dep(LOG4J + ":${a}"), props="<a>${b}</a><b>${a}</b>"))) == []
    assert deps(jvm(pom(dep(LOG4J + ":${nobody.knows}") + dep("${group}:thing:1")))) == []


@pytest.mark.parametrize("version", ["[2.0,3.0)", "LATEST", "RELEASE"])
def test_a_range_is_not_a_version(jvm, version):
    assert deps(jvm(pom(dep(f"{LOG4J}:{version}")))) == []


def test_every_place_of_a_pom_is_read(jvm):
    bad = dep("nope.group:nope-%d:1")
    tail = (f"<dependencyManagement><dependencies>{bad % 1}</dependencies></dependencyManagement>"
            f"<profiles><profile><dependencies>{bad % 2}</dependencies></profile></profiles>"
            "<build><plugins><plugin><artifactId>maven-nope-plugin</artifactId><version>1</version>"
            f"<dependencies>{bad % 3}</dependencies></plugin></plugins></build>")
    res = jvm(pom(tail=tail))
    assert deps(res) == GONE * 4 and "org.apache.maven.plugins:maven-nope-plugin" in text_of(res, "deps.hallucinated")


def test_a_module_of_the_same_repository_is_not_looked_up(jvm):
    core = pom().replace("<artifactId>app<", "<artifactId>core<")
    assert deps(jvm({"core/pom.xml": core, "pom.xml": pom(dep("com.acme:core:${project.version}"))})) == []


def test_the_eclipse_marker_plugin_is_not_looked_up(jvm):
    plugin = "<groupId>org.eclipse.m2e</groupId><artifactId>lifecycle-mapping</artifactId><version>1.0.0</version>"
    tail = f"<build><pluginManagement><plugins><plugin>{plugin}</plugin></plugins></pluginManagement></build>"
    assert deps(jvm(pom(tail=tail))) == []


def test_an_exclusion_is_not_a_dependency(jvm):
    extra = "<exclusions><exclusion><groupId>nope.x</groupId><artifactId>y</artifactId></exclusion></exclusions>"
    assert deps(jvm(pom(dep("com.google.guava:guava:33.0.0-jre", extra)))) == []


# ------------------------------------------------------------------------------------------------ other repositories, private names

REPOSITORY = "<repositories><repository><id>x</id><url>https://repo.acme.example/maven</url></repository></repositories>"


def test_with_another_repository_a_missing_name_is_unverified_and_the_repository_is_reported(jvm):
    res = jvm(pom(dep("com.acme.inhouse:thing:1.0"), tail=REPOSITORY))
    assert deps(res) == [("deps.untrusted_source", "fix"), *UNSURE] and "other repositories" in text_of(res, "deps.unverified")


def test_a_trusted_repository_is_not_reported(jvm):
    jvm.repo.write(".aigate/lite.toml", ON + 'trusted_sources = ["https://repo.acme.example/"]\n')
    jvm.repo.commit("config")
    assert deps(jvm(pom(tail=REPOSITORY))) == []


def test_google_artifacts_and_snapshots_are_not_called_invented(jvm):
    assert deps(jvm(pom(dep("androidx.core:core-ktx:1.13.0")))) == UNSURE
    assert deps(jvm(pom(dep("com.acme:other:1.0-SNAPSHOT")))) == UNSURE


def test_a_parent_that_central_does_not_have_may_bring_its_own_repositories(jvm):
    head = "<parent><groupId>com.corp</groupId><artifactId>corp-parent</artifactId><version>7</version></parent>"
    assert ("deps.hallucinated", "fix") not in deps(jvm(pom(dep("com.corp:thing:1"), head=head)))
    head = "<parent><groupId>org.springframework.boot</groupId><artifactId>spring-boot-starter-parent</artifactId><version>3.3.0</version></parent>"
    assert deps(jvm(pom(dep("com.corp:thing:1"), head=head))) == GONE


@pytest.mark.parametrize("pattern", ["com.acme.*", "com.acme.secret", "com.acme.secret:*", "com.acme.secret:core"])
def test_a_private_name_is_never_looked_up(pattern):
    cfg = {**aigate.DEFAULT_CONFIG["deps"], "private": [pattern]}
    files = {"pom.xml": pom(dep("com.acme.secret:core:1")), "build.gradle": "dependencies { implementation 'com.acme.secret:core:1' }",
             "gradle/libs.versions.toml": '[libraries]\nx = "com.acme.secret:core:1"\n'}
    for path, text in files.items():
        found, wanted = aigate.jvm_requirements(lambda p: None, path, text, None, set(), cfg)
        assert found == [] and wanted == [], (path, pattern)
        assert len(aigate.jvm_requirements(lambda p: None, path, text, None, set(), aigate.DEFAULT_CONFIG["deps"])[1]) == 1


# ------------------------------------------------------------------------------------------------ hostile XML

@pytest.mark.parametrize("doctype", ['<!DOCTYPE project [<!ENTITY x SYSTEM "file:///etc/passwd">]>', "<!DOCTYPE project>",
                                     '<!DOCTYPE p [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>', '<!doctype x SYSTEM "http://x.example/a.dtd">'])
def test_a_document_type_is_refused_and_said_so(jvm, doctype):
    text = pom(dep(LOG4J + ":2.14.1")).replace("<project", doctype + "\n<project", 1)
    started = time.monotonic()
    res = jvm(text)
    assert deps(res) == [] and [f["path"] for f in find(res, "gate.not_scanned")] == ["pom.xml"] and time.monotonic() - started < 20
    assert "gate.error" not in {f["rule"] for f in res["findings"]}


@pytest.mark.parametrize("text", ["", "<project>", "not xml", "<project><dependencies/></project>", "<other/>", "\ufeff" + pom(), "open", "nested"])
def test_a_broken_empty_or_deep_pom_never_crashes(jvm, text):
    deep = "<a>" * 60000
    text = {"open": deep, "nested": f"<project>{deep}{deep.replace('<', '</')}</project>"}.get(text, text)
    res = jvm({"pom.xml": text, "x.txt": "x\n"})
    assert "gate.error" not in {f["rule"] for f in res["findings"]}


# ------------------------------------------------------------------------------------------------ Gradle

GRADLE = [
    "implementation '{}'", 'implementation "{}"', 'implementation("{}")', "testImplementation('{}') {{ transitive = false }}",
    'implementation(platform("{}"))', "implementation group: '{g}', name: '{a}', version: '{v}'",
    'implementation(group = "{g}", name = "{a}", version = "{v}")', "classpath '{}'", 'kapt("{}")', "api '{}@aar'", "implementation '{}:sources'",
    "implementation(\n        '{}'\n    )"]


@pytest.mark.parametrize("name", ["build.gradle", "build.gradle.kts"])
@pytest.mark.parametrize("line", GRADLE)
def test_the_spellings_of_a_gradle_dependency(line, name):
    text = "plugins { id 'java' }\ndependencies {\n    " + line.format("g.x:a-b:1.2", g="g.x", a="a-b", v="1.2") + "\n}\n"
    _found, wanted = aigate.jvm_requirements(lambda p: None, name, text, None, set(), aigate.DEFAULT_CONFIG["deps"])
    assert [(d.name, d.spec) for d, _ in wanted] == [("g.x:a-b", "1.2")]


def test_gradle_findings_and_lines(jvm):
    text = "dependencies {\n    implementation 'com.google.guava:guava:33.0.0-jre'\n    implementation '" + LOG4J + ":2.14.1'\n    api 'nope.x:y:1'\n}\n"
    res = jvm({"app/build.gradle": text})
    assert sorted((f["rule"], f["line"]) for f in res["findings"]) == [("deps.hallucinated", 4), ("deps.vulnerable", 3)]


@pytest.mark.parametrize("text", [
    "// implementation 'nope.x:y:1'\n", "/* dependencies { implementation 'nope.x:y:1' } */\n", "dependencies { implementation project(':core') }\n",
    "dependencies { implementation libs.guava }\n", "dependencies { implementation files('libs/a.jar') }\n", "println 'nope.x:y:1'\n",
    "dependencies { implementation(\"com.google.guava:guava:33.0.0-jre\") { exclude group: 'nope', module: 'x' } }\n",
    'dependencies { implementation "$group:thing:1" }\n', "dependencies {\n", "dependencies { implementation 'unclosed\n}\n", "'''\n", "\\"])
def test_what_is_not_a_gradle_dependency(jvm, text):
    res = jvm({"build.gradle": text, "x.txt": "x\n"})
    assert deps(res) == [] and "gate.error" not in {f["rule"] for f in res["findings"]}


@pytest.mark.parametrize("head", ["def v = '2.14.1'\n", 'val v = "2.14.1"\n', "ext.v = '2.14.1'\n", "ext {\n    v = '2.14.1'\n}\n"])
def test_a_gradle_variable_gives_the_version(jvm, head):
    for use in ("$v", "${v}"):
        assert deps(jvm({"build.gradle": head + f'dependencies {{ implementation "{LOG4J}:{use}" }}\n'})) == VULN


def test_a_gradle_property_and_an_unknown_variable(jvm):
    files = {"gradle.properties": "logVersion=2.14.1\n", "app/build.gradle": f'dependencies {{ implementation "{LOG4J}:$logVersion" }}\n'}
    assert deps(jvm(files)) == VULN
    assert deps(jvm({"app/build.gradle": f'dependencies {{ implementation "{LOG4J}:$nobody" }}\n'})) == []


def test_other_repositories_of_a_gradle_build(jvm):
    use = {"build.gradle": "dependencies { implementation 'com.acme:thing:1' }\n"}
    assert deps(jvm(use)) == GONE
    assert deps(jvm({**use, "settings.gradle": "dependencyResolutionManagement { repositories { google(); mavenCentral() } }\n"})) == UNSURE
    assert deps(jvm({**use, "settings.gradle": "includeBuild 'build-logic'\n"})) == UNSURE
    res = jvm({**use, "settings.gradle": "dependencyResolutionManagement { repositories { maven { url 'https://repo.acme.example/m' } } }\n"})
    assert deps(res) == [("deps.untrusted_source", "fix"), *UNSURE]


def test_the_name_of_a_property_is_not_a_repository_url(jvm):
    text = 'repositories { maven { url = uri(file(System.getProperty("maven.repo"))) }; mavenCentral() }\n'
    assert deps(jvm({"build.gradle.kts": text})) == []
    assert deps(jvm({"build.gradle.kts": text + 'publishing { repositories { maven { url = uri("https://up.example/m") } } }\n'})) == []


def test_a_version_catalog(jvm):
    text = ('[versions]\nlog = "2.14.1"\n\n[libraries]\nguava = "com.google.guava:guava:33.0.0-jre"\n'
            f'log4j = {{ module = "{LOG4J}", version.ref = "log" }}\nbad = {{ group = "nope.x", name = "y", version = "1" }}\n'
            'strict = { module = "' + LOG4J + '", version = { strictly = "2.24.0" } }\n[plugins]\nx = { id = "a.b", version = "1" }\n')
    assert deps(jvm({"gradle/libs.versions.toml": text})) == GONE + VULN
    jvm.repo.commit("base")
    assert deps(jvm({"gradle/libs.versions.toml": text + "# note\n"})) == []
    assert deps(jvm({"gradle/libs.versions.toml": "[libraries\n"})) == UNSURE


# ------------------------------------------------------------------------------------------------ switch, agent, time

def test_nothing_happens_until_the_ecosystem_is_switched_on(jvm):
    jvm.repo.write(".aigate/lite.toml", "")
    jvm.repo.commit("config")
    res = jvm({"pom.xml": "<!DOCTYPE x>" + pom(dep("nope.x:y:1")), "build.gradle": "dependencies { api 'nope.x:y:1' }\n"})
    assert deps(res) == [] and find(res, "gate.not_scanned") == []


def test_an_agent_is_never_softer(jvm):
    rank = aigate.ACTION_RANK
    cases = [pom(dep("nope.x:y:1")), pom(dep(LOG4J + ":2.14.1")), pom(dep(LOG4J + ":2.99")), pom(dep("com.flaky:lib:1")), pom(tail=REPOSITORY),
             pom(dep("com.gooogle.guava:guava:1.0")), pom(dep("androidx.core:core-ktx:1.13.0")), "<!DOCTYPE x>" + pom()]
    for text in cases:
        def level(res):
            return {(f["rule"], f["line"]): rank[f["action"]] for f in res["findings"] if f["rule"].startswith(("deps.", "gate.not_scanned"))}
        person, agent = level(jvm(text)), level(jvm.repo.check(env=AGENT))
        assert person and all(agent.get(k, 0) >= v for k, v in person.items()), text


def test_a_large_or_odd_gradle_file_is_read_in_linear_time():
    for text in ("dependencies {" * 30000, "'" * 200000, "/*" * 100000, "dependencies { x \"" + "$" * 200000, "a:" * 200000, "{" * 300000,
                 "dependencies { implementation '" + "a." * 100000 + ":b:1' }"):
        started = time.monotonic()
        aigate.jvm_requirements(lambda p: None, "build.gradle", text, None, set(), aigate.DEFAULT_CONFIG["deps"])
        assert time.monotonic() - started < 5, text[:30]
