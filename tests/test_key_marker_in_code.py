"""Code that strips or looks for the BEGIN and END markers of a private key holds no key: a person is not blocked for it. The markers
with anything like a key between or near them still are, and an AI agent's result is the same as before."""
import pytest

from conftest import find

HEAD = "-----BEGIN " + "PRIVATE KEY-----"
TAIL = "-----END " + "PRIVATE KEY-----"
RSA_HEAD, RSA_TAIL = HEAD.replace("PRIVATE", "RSA PRIVATE"), TAIL.replace("PRIVATE", "RSA PRIVATE")
BODY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7VJTUt9Us8cKj"      # 64 characters, not a key
AGENT = {"AIGATE_PROVENANCE": "agent"}

MARKERS_ONLY = {
    "java-replace": ("A.java", f'class A {{\n    String strip(String k) {{\n        return k.replace("{HEAD}", "").replace("{TAIL}", "")'
                               '.replaceAll("\\\\s", "");\n    }\n}\n'),
    "java-constants": ("A.java", f'class A {{\n    static final String HEAD = "{HEAD}";\n    static final String TAIL = "{TAIL}";\n}}\n'),
    "java-indexof": ("A.java", f'class A {{\n    String body(String k) {{\n        int from = k.indexOf("{HEAD}") + 27;\n'
                               f'        return k.substring(from, k.indexOf("{TAIL}"));\n    }}\n}}\n'),
    "java-error-between": ("A.java", f'class A {{\n    void check(String k) {{\n        if (!k.startsWith("{HEAD}")) {{\n'
                                     '            throw new IllegalArgumentException("Invalid private key header");\n        }\n'
                                     f'        int end = k.indexOf("{TAIL}");\n    }}\n}}\n'),
    "python-replace": ("a.py", f'def strip(k):\n    return k.replace("{RSA_HEAD}", "").replace("{RSA_TAIL}", "")\n'),
    "python-wrap": ("a.py", f'def wrap(body):\n    return "{HEAD}\\n" + body + "\\n{TAIL}\\n"\n'),
    "js-replace": ("a.js", f"export const strip = (k) => k\n  .replace('{HEAD}', '')\n  .replace('{TAIL}', '');\n"),
    "js-regex": ("a.js", f"export const strip = (k) => k.replace(/{HEAD}/g, '').replace(/{TAIL}/g, '');\n"),
    "go-constants": ("a.go", f'package a\n\nconst head = "{HEAD}"\nconst tail = "{TAIL}"\n'),
}

STILL_A_KEY = {
    "one-literal": ("A.java", f'class A {{\n    String k = "{HEAD}\\n{BODY}\\n{TAIL}";\n}}\n'),
    "literal-per-line": ("A.java", f'class A {{\n    String k = "{HEAD}\\n" +\n        "{BODY}\\n" +\n        "{TAIL}";\n}}\n'),
    "short-literal-between": ("A.java", f'class A {{\n    String k = "{HEAD}\\n" + "MIIEvQIBADAN" + "\\n{TAIL}";\n}}\n'),
    "body-constant-between": ("a.py", f'HEAD = "{HEAD}"\nBODY = "{BODY}"\nTAIL = "{TAIL}"\n'),
    "body-after-the-markers": ("a.py", f'HEAD = "{HEAD}"\nTAIL = "{TAIL}"\nBODY = "{BODY}"\n'),
    "body-far-after-the-markers": ("a.py", f'HEAD = "{HEAD}"\nTAIL = "{TAIL}"\n' + "\n" * 30 + f'BODY = "{BODY}"\n'),
    "body-far-before-the-markers": ("a.py", f'BODY = "{BODY}"\n' + "\n" * 30 + f'HEAD = "{HEAD}"\nTAIL = "{TAIL}"\n'),
    "unquoted-body-between": ("a.sh", f'#!/bin/sh\necho "{HEAD}"\necho {BODY}\necho "{TAIL}"\n'),
    "triple-quoted": ("a.py", f'KEY = """{HEAD}\n{BODY}\n{TAIL}\n"""\n'),
    "template-literal": ("a.js", f"const k = `{HEAD}\n{BODY}\n{TAIL}`;\n"),
    "very-short-body": ("a.py", f'KEY = """{HEAD}\nb3Bl\n{TAIL}\n"""\n'),
    "key-file": ("deploy/a.key", f"{HEAD}\n{BODY}\n{TAIL}\n"),
    "a-key-after-the-markers": ("a.py", f'def strip(k):\n    return k.replace("{HEAD}", "").replace("{TAIL}", "")\n' + "\n" * 14
                                + f'KEY = """{HEAD}\n{BODY}\n{TAIL}\n"""\n'),
}


def check(repo, case, *args, env=None):
    path, text = case
    repo.write("a.txt", "x\n")
    repo.commit("base")
    repo.write(path, text)
    repo.git("add", "-A")
    return repo.check("--offline", *args, env=env or {})


@pytest.mark.parametrize("case", MARKERS_ONLY.values(), ids=MARKERS_ONLY)
def test_code_that_only_names_the_markers_is_not_a_key_for_a_person(repo, case):
    assert not find(check(repo, case), "secrets.hardcoded")


@pytest.mark.parametrize("case", MARKERS_ONLY.values(), ids=MARKERS_ONLY)
def test_an_agent_is_still_blocked_for_the_markers(repo, case):
    assert [f["action"] for f in find(check(repo, case, env=AGENT), "secrets.hardcoded")] == ["block"]


def test_strict_judges_a_person_like_an_agent(repo):
    assert find(check(repo, MARKERS_ONLY["java-replace"], "--strict"), "secrets.hardcoded")


@pytest.mark.parametrize("env", [pytest.param({}, id="person"), pytest.param(AGENT, id="agent")])
@pytest.mark.parametrize("case", STILL_A_KEY.values(), ids=STILL_A_KEY)
def test_a_key_near_or_between_the_markers_is_still_blocked(repo, case, env):
    assert [f["action"] for f in find(check(repo, case, env=env), "secrets.hardcoded")][:1] == ["block"]
