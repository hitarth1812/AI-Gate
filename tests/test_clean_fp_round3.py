"""False findings met when the clean set grew to 25 repositories. Each test names the line that showed it, and each has the
neighbouring line that must still be found, for a person and for an AI agent."""
import pytest

from conftest import find

HEADER = "-----BEGIN " + "PRIVATE KEY-----"
END = "-----END " + "PRIVATE KEY-----"
BODY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7VJTUt9Us8cKj"      # 64 characters, not a key
WHO = [pytest.param({}, id="person"), pytest.param({"AIGATE_PROVENANCE": "agent"}, id="agent")]


def staged(repo, path, text, env):
    repo.write("a.txt", "x\n")
    repo.commit("base")
    repo.write(path, text)
    repo.git("add", "-A")
    return repo.check("--offline", env=env)


# ---- clean-java-pgjdbc docs/content/documentation/ssl.md:129 and use.md:174: prose that names the header of a key file

@pytest.mark.parametrize("env", WHO)
def test_documentation_that_names_the_key_header_in_a_code_span_is_not_a_key(repo, env):
    text = (f"# Keys\n\nThe driver reads the file as PEM if it contains the `{HEADER}` header, otherwise as DER.\n\nMore text: see\n"
            "[the script](https://raw.example.com/example/example/master/certificates/Makefile).\n")
    assert not find(staged(repo, "docs/ssl.md", text, env), "secrets.hardcoded")


@pytest.mark.parametrize("env", WHO)
@pytest.mark.parametrize("text", [
    f"{HEADER}\n{BODY}\n{BODY}\n{END}\n",
    f"{HEADER}\n",                                                       # a pasted header without a code span still counts
    f"`{HEADER}`\n{BODY}\n",
    f"see `{HEADER}`\n",                                                 # nothing after it on the line
    f"The key `{HEADER}` is:\n\n{BODY}\n",                                # prose first, then the body
    f"The key `{HEADER}` is:\n\nsee below\n\n> {BODY}\n",
    f"The key `{HEADER}{BODY}{END}` works.\n",
    f"`{HEADER}` and {BODY}\n",
], ids=["key", "header", "span-body", "span-ends-line", "prose-body", "quoted-body", "one-line", "same-line"])
def test_a_key_in_documentation_is_still_blocked(repo, env, text):
    assert find(staged(repo, "docs/ssl.md", "# Keys\n\n" + text, env), "secrets.hardcoded")


# ---- clean-java-pgjdbc docker/postgres-server/scripts/post-startup.sh:67: the output of a command

@pytest.mark.parametrize("env", WHO)
def test_a_secret_named_variable_set_from_a_command_is_not_a_literal(repo, env):
    res = staged(repo, "up.sh", '#!/bin/sh\npassword_encryption="$(get_password_encryption)"\necho "$password_encryption"\n', env)
    assert not find(res, "secrets.generic")


@pytest.mark.parametrize("env", WHO)
@pytest.mark.parametrize("value", ["$(echo,Tr0ub4dor8Zq)", "Tr0ub4dor$(x)8Zq!", "$Tr0ub4dor8Zq)"], ids=["argument", "inside", "half"])
def test_a_literal_next_to_a_command_substitution_is_still_found(repo, env, value):
    assert find(staged(repo, "up.sh", f'#!/bin/sh\ndb_password="{value}"\n', env), "secrets.generic")


# ---- clean-js-debug src/node.js:32: a package named only as an optional peer

@pytest.mark.parametrize("env", WHO)
def test_an_optional_peer_dependency_counts_as_declared(repo, env):
    repo.write("package.json", '{\n "name": "a", "version": "1.0.0",\n "peerDependenciesMeta": {"express": {"optional": true}}\n}\n')
    repo.commit("base")
    repo.write("a.js", "const e = require('express');\nconst r = require('react');\nmodule.exports = [e, r];\n")
    repo.git("add", "-A")
    hits = find(repo.check(env=env), "deps.undeclared")                    # both exist in the recorded registry
    assert [f["line"] for f in hits] == [2], hits                          # react is named nowhere


# ---- clean-java-*, clean-rs-*: comments that document an interface, a format placeholder or a sibling function

@pytest.mark.parametrize("env", WHO)
@pytest.mark.parametrize("comment", [
    "Implement this interface for your own strategies.",                 # slf4j Appender.java:24, pgjdbc ArrayAssistant.java:9
    "information about how to implement this method.",                   # serde ser/mod.rs:238, de/mod.rs:558
    "If you manually implement this, recursion needs care.",             # serde de/mod.rs:577
    "We must implement this unsafely because that is what the",          # pgjdbc PgSQLXML.java:133
    "can use a {@code %s} placeholder for the description",              # junit4 ExpectedException.java:105
    "This is a simplified version of `to_writer` that ignores",          # bitflags parser.rs:166
], ids=["interface", "how-to", "manually", "must", "format", "sibling"])
def test_a_comment_that_documents_code_is_not_a_placeholder(repo, env, comment):
    assert not find(staged(repo, "A.java", f"class A {{\n  // {comment}\n  int a = 1;\n}}\n", env), "code.placeholder")


@pytest.mark.parametrize("env", WHO)
@pytest.mark.parametrize("comment", [
    "implement this", "Implement this later", "need to implement this", "you should implement this", "TODO: implement this interface",
    "placeholder for the real check", "This is a placeholder for the parser", "This is a simplified version", "implement me",
    "This is a simplified version of the real algorithm", "TODO: explain how to implement this method; implement this",
])
def test_a_real_placeholder_comment_is_still_found(repo, env, comment):
    assert find(staged(repo, "A.java", f"class A {{\n  // {comment}\n  int a = 1;\n}}\n", env), "code.placeholder")
