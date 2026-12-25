"""Property tests for the readers of files the tool does not own: YAML, XML, Gradle, TOML manifests, Dockerfiles, scripts and the string
decoders. A reader never crashes, never hangs, and gives an answer of the documented shape. scripts/fuzz.py runs them for longer."""
import pytest

pytest.importorskip("hypothesis")
from hypothesis import given, strategies as st   # noqa: E402

from conftest import aigate   # noqa: E402
from test_fuzz import ANYTEXT, CODEISH, SETTINGS, timed   # noqa: E402


def words(*parts):
    """Text put together from the words a format is made of: it gets much deeper into a reader than random characters do."""
    return st.lists(st.sampled_from(parts), max_size=60).map("".join)


YAML = words("on:", "jobs:", "steps:", "run:", "uses:", " |", " >-", "\n", "\n  ", "\n    ", "- ", ": ", "a", "'", '"', "{", "}", "[", "]", ",", "#", "&x ", "*x",
             "\t", "\r\n", "pytest || true", "${{ secrets.X }}", "acme/a@v1", "---", "...", "\\", "permissions: write-all", "if: false")
GRADLE = words("dependencies", "publishing", "repositories", " {", "}", "\n", "'", '"', "\'\'\'", '"""', "implementation ", "g.x:a:1", "$v", "${v}", "(", ")", "//",
               "/*", "*/", "group: ", "name: ", "version: ", ", ", "maven { url ", "https://x.example", "\\", "def v = '1'", "google()")
XML = words("<project>", "</project>", "<dependencies>", "</dependencies>", "<dependency>", "</dependency>", "<groupId>", "</groupId>", "<artifactId>", "</artifactId>",
            "<version>", "</version>", "<properties>", "</properties>", "<a>", "</a>", "${a}", "a", "&amp;", "&x;", "<!--", "-->", "<![CDATA[", "]]>", "<?x?>",
            "<!DOCTYPE x>", "<parent>", "</parent>", "\n", "\x00")
TOML = words("[dependencies]", "[workspace.dependencies]", "[target.'cfg(unix)'.dependencies]", "[libraries]", "[versions]", "[patch.crates-io]", "\n", "a = ", "b.c = ",
             '"1"', '"g:a:1"', "{ version = \"1\" }", "{ path = \"../x\" }", "{ git = \"https://x\" }", "{ module = \"g:a\", version.ref = \"v\" }", "3", "[]", "true")
SHELL = words("curl ", "https://x.example/a", " | ", "sh", "&&", "||", " true", "pytest", "\n", "\\\n", "'", '"', "<<EOF", "EOF", "$(", ")", "`", "FROM ", "x:latest", " AS b",
              "ENV A_TOKEN=", "COPY .env .", "RUN ", "--mount=x", "[", "]", "#", "echo $A_TOKEN", "iwr x | iex")


@SETTINGS
@given(text=st.one_of(YAML, CODEISH, ANYTEXT))
def test_the_yaml_reader(text):
    nodes = timed(aigate.yaml_nodes, text)
    assert nodes is None or all(isinstance(n.value, str) and 1 <= n.line <= text.count("\n") + 1 for n in nodes)


def infra(path, text):
    class Change:
        added, removed = dict(enumerate(text.split("\n"), 1)), []
    Change.path = path

    class Ctx:
        cfg, full, agent = {"ci": {"trusted_actions": []}}, False, False

        def new_text(self, fc):
            return text
    return aigate._infra_file(Ctx(), Change())


@pytest.mark.parametrize("path", [".github/workflows/a.yml", ".gitlab-ci.yml", "Dockerfile", "a.sh", "a.ps1"])
@SETTINGS
@given(text=st.one_of(YAML, SHELL, CODEISH))
def test_the_rules_for_ci_files_containers_and_scripts(path, text):
    assert all(f.rule in aigate.RULES and f.line for f in timed(infra, path, text))


@pytest.mark.parametrize("path", ["pom.xml", "build.gradle", "settings.gradle.kts", "gradle/libs.versions.toml"])
@SETTINGS
@given(text=st.one_of(XML, GRADLE, TOML, CODEISH, ANYTEXT), old=st.one_of(st.none(), XML, GRADLE, TOML))
def test_the_build_files_of_java_and_kotlin(path, text, old):
    found, wanted = timed(aigate.jvm_requirements, lambda p: None, path, text, old, set(), aigate.DEFAULT_CONFIG["deps"])
    assert all(d.name.count(":") == 1 for d, _ in wanted) and all(f.rule in aigate.RULES for f in found)


@SETTINGS
@given(text=st.one_of(TOML, CODEISH, ANYTEXT), old=st.one_of(st.none(), TOML))
def test_the_cargo_manifest(text, old):
    found, wanted = timed(aigate.cargo_requirements, text, old, "Cargo.toml", set(), aigate.DEFAULT_CONFIG["deps"])
    assert all(isinstance(d.name, str) and isinstance(d.spec, str) for d, _ in wanted) and all(f.rule in aigate.RULES for f in found)


@SETTINGS
@given(spec=st.text(alphabet="0123456789.*^~<>=, xX-+a", max_size=30), version=st.text(alphabet="0123456789.-+a", max_size=20))
def test_a_cargo_requirement(spec, version):
    assert timed(aigate.cargo_allows, spec, version) in (True, False, None)
