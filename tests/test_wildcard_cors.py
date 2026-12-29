"""`Access-Control-Allow-Origin: *` is written as two strings (a header name and its value). The header name must be found although it
is text inside quotes, and text that only shows such code must not be."""
import pytest

from conftest import find

SHAPES = ["res.setHeader('Access-Control-Allow-Origin', '*');", 'res.header("Access-Control-Allow-Origin", "*");',
          "const headers = { 'Access-Control-Allow-Origin': '*' };", "headers.set('Access-Control-Allow-Origin', '*');",
          "return { status: 200, headers: {\n    'Access-Control-Allow-Origin': '*',\n  } };", "app.use(cors());", "app.use(cors({ origin: '*' }));"]
NOT = ["res.setHeader('Access-Control-Allow-Origin', 'https://shop.example.com');", "res.setHeader('Access-Control-Allow-Origin', origin);",
       "const help = \"call res.setHeader('Access-Control-Allow-Origin', '*') in a demo only\";",
       "// res.setHeader('Access-Control-Allow-Origin', '*');", "res.setHeader('Access-Control-Allow-Methods', '*');"]


def cors(repo, name, line, who):
    repo.write(name, "export function setup(app, res, headers, origin) {\n  " + line + "\n}\n")
    repo.add()
    return [f["line"] for f in find(repo.check("--offline", env={"AIGATE_PROVENANCE": who}), "security.insecure_default")]


@pytest.mark.parametrize("who", ["person", "agent"])
@pytest.mark.parametrize("name", ["src/server.js", "src/server.ts"])
@pytest.mark.parametrize("line", SHAPES)
def test_every_origin_allowed_is_reported(repo, name, line, who):
    assert cors(repo, name, line, who) == [3 if "\n" in line else 2]


@pytest.mark.parametrize("who", ["person", "agent"])
@pytest.mark.parametrize("line", NOT)
def test_a_named_origin_a_comment_or_a_string_that_shows_the_call_is_not(repo, line, who):
    assert cors(repo, "src/server.js", line, who) == []
