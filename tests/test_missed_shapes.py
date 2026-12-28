"""Everyday shapes that several rules did not see: SQL put together in a variable, a token made by a weak random call in a function
that is named for it, a CI secret printed through `env:`, a build argument or key file in an image layer, and secrets given as a
typed constant, a default or a header. Each comes with the look-alikes that must stay quiet."""
import json
import re

import pytest

from conftest import aigate, find

AGENT = {"AIGATE_PROVENANCE": "agent"}
VALUE = "Zr8pQm4xV" + "b7Kc2NwJt5s"                                  # built at run time: no literal here may look like a secret
LONG = VALUE + "Lq3Rt9"
HEX = "9f86d081884c7d659a2feaa0c55ad015" + "a3bf4f1b2b0b822cd15d6c15b0f00a08"


def levels(repo, path, text, rule, test_path=False):
    """The (line, action) pairs of `rule` for a person and for an agent."""
    repo.write(path, text)
    repo.add()
    return [[(f["line"], f["action"]) for f in find(repo.check("--offline", env=env), rule) if f["path"] == path]
            for env in ({}, AGENT)]


# ------------------------------------------------------------------------------------------------ SQL through a variable

def py(body, head=""):
    return f"{head}def get(cur, name, ids, flag):\n" + "".join(f"    {ln}\n" for ln in body)


SQL_PY = {
    "concat": (['q = "SELECT * FROM users WHERE name = \'" + name + "\'"', "cur.execute(q)"], 3),
    "f-string": (['q = f"DELETE FROM users WHERE name = \'{name}\'"', "return cur.execute(q)"], 3),
    "format": (['q = "SELECT * FROM users WHERE name = \'{}\'".format(name)', "cur.execute(q)"], 3),
    "percent": (['q = "SELECT * FROM users WHERE name = \'%s\'" % name', "cur.execute(q)"], 3),
    "appended": (['q = "SELECT * FROM users"', "q += \" WHERE name = '\" + name + \"'\"", "cur.execute(q)"], 4),
    "in a branch": (['q = "SELECT * FROM users"', "if flag:", "    q = q + \" WHERE name = '\" + name + \"'\"", "cur.execute(q)"], 5),
    "typed": (['q: str = f"SELECT * FROM users WHERE name = \'{name}\'"', "cur.execute(q)"], 3),
}


@pytest.mark.parametrize("shape", SQL_PY)
def test_sql_built_in_a_python_variable_is_reported_where_it_runs(repo, shape):
    body, line = SQL_PY[shape]
    assert levels(repo, "app/db.py", py(body), "security.sql_injection") == [[(line, "fix")]] * 2


@pytest.mark.parametrize("body", [
    ['q = "SELECT * FROM users WHERE name = %s"', "cur.execute(q, (name,))"],
    ['q = "SELECT * FROM users"', "if flag:", '    q += " WHERE name = %s"', "cur.execute(q, (name,))"],
    ['marks = ", ".join("?" for _ in ids)', 'q = f"SELECT * FROM users WHERE id IN ({marks})"', "cur.execute(q, ids)"],
    ['marks = ",".join(["%s"] * len(ids))', 'q = "SELECT * FROM users WHERE id IN (" + marks + ")"', "cur.execute(q, ids)"],
    ['q = f"SELECT * FROM {TABLE} WHERE name = %s"', "cur.execute(q, (name,))"],
    ['q = f"SELECT * FROM users LIMIT {int(name)}"', "cur.execute(q)"],
    ['order = "ASC" if flag else "DESC"', 'q = f"SELECT * FROM users ORDER BY id {order}"', "cur.execute(q)"],
    ['q = f"SELECT * FROM users WHERE name = \'{name}\'"', "print(q)", 'q = "SELECT 1"', "cur.execute(q)"],
    ['msg = f"select a user named {name}"', "print(msg)"],
], ids=["bound", "bound, appended", "marks", "marks by count", "constant table", "a number", "fixed words", "assigned again", "no query"])
def test_sql_in_a_variable_without_outside_text_is_accepted(repo, body):
    assert levels(repo, "app/db.py", py(body, 'TABLE = "users"\n\n\n'), "security.sql_injection") == [[], []]


def test_sql_built_in_a_variable_is_a_warning_for_a_person_in_a_test_file(repo):
    body, line = SQL_PY["concat"]
    assert levels(repo, "tests/test_db.py", py(body), "security.sql_injection") == [[(line, "warn")], [(line, "fix")]]


JS_SQL = {
    "template": "  const q = `SELECT * FROM users WHERE name = '${name}'`;\n  return db.query(q);\n",
    "concat": "  const q = \"SELECT * FROM users WHERE name = '\" + name + \"'\";\n  return db.query(q);\n",
    "let, later": "  let q;\n  q = `DELETE FROM users WHERE name = '${name}'`;\n  return db.execute(q, []);\n",
    "many lines": "  const q = `\n    SELECT *\n    FROM users\n    WHERE name = '${name}'\n  `;\n  return db.query(q);\n",
}


@pytest.mark.parametrize("shape", JS_SQL)
def test_sql_built_in_a_javascript_variable_is_reported(repo, shape):
    text = "function get(db, name) {\n" + JS_SQL[shape] + "}\nmodule.exports = { get };\n"
    line = text[:text.index("return db")].count("\n") + 1
    assert levels(repo, "src/db.js", text, "security.sql_injection") == [[(line, "fix")]] * 2


@pytest.mark.parametrize("body", [
    "  const q = 'SELECT * FROM users WHERE name = $1';\n  return db.query(q, [name]);\n",
    "  const q = `SELECT * FROM ${TABLE} WHERE name = $1`;\n  return db.query(q, [name]);\n",
    "  const marks = ids.map(() => '?').join(',');\n  const q = `SELECT * FROM users WHERE id IN (${marks})`;\n  return db.query(q, ids);\n",
    "  const q = sql`SELECT * FROM users WHERE name = ${name}`;\n  return db.query(q);\n",
    "  const q = `SELECT * FROM users WHERE name = '${name}'`;\n  console.info(q);\n",
    "  const q = `select a user named ${name}`;\n}\nfunction other(db, q) {\n  return db.query(q);\n",
], ids=["bound", "constant table", "marks", "tagged", "not run", "another function"])
def test_javascript_sql_in_a_variable_without_outside_text_is_accepted(repo, body):
    text = "const TABLE = 'users';\nfunction get(db, name, ids) {\n" + body + "}\nmodule.exports = { get };\n"
    assert levels(repo, "src/db.js", text, "security.sql_injection") == [[], []]


GO = 'package a\n\nimport (\n\t"database/sql"\n\t"fmt"\n)\n\nconst table = "users"\n\n' \
     'func Get(db *sql.DB, name string, ids []any) (*sql.Rows, error) {\n%s}\n\nvar _ = fmt.Sprint\n'


@pytest.mark.parametrize("body, line", [
    ("\tq := \"SELECT * FROM users WHERE name = '\" + name + \"'\"\n\treturn db.Query(q)\n", 12),
    ("\tq := fmt.Sprintf(\"SELECT * FROM users WHERE name = '%s'\", name)\n\treturn db.Query(q)\n", 12),
    ("\tq := fmt.Sprintf(`DELETE FROM users WHERE name = '%s'`, name)\n\treturn db.QueryContext(ctx, q)\n", 12),
])
def test_sql_built_in_a_go_variable_is_reported(repo, body, line):
    assert levels(repo, "a.go", GO % body, "security.sql_injection") == [[(line, "fix")]] * 2


@pytest.mark.parametrize("body", [
    '\tq := "SELECT * FROM users WHERE name = $1"\n\treturn db.Query(q, name)\n',
    '\tq := fmt.Sprintf("SELECT * FROM users LIMIT %d", len(ids))\n\treturn db.Query(q)\n',
    '\tmarks := strings.Repeat("?,", len(ids)-1) + "?"\n\tq := fmt.Sprintf("SELECT * FROM users WHERE id IN (%s)", marks)\n\treturn db.Query(q, ids...)\n',
])
def test_go_sql_in_a_variable_without_outside_text_is_accepted(repo, body):
    assert levels(repo, "a.go", GO % body, "security.sql_injection") == [[], []]


# ------------------------------------------------------------------------------------------------ a weak random call in a token maker

@pytest.mark.parametrize("path, text, line", [
    ("app/t.py", "import random\nimport string\n\n\ndef reset_token():\n    return ''.join(random.choice(string.digits) for _ in range(9))\n", 6),
    ("app/t.py", "import random\n\n\ndef make_otp():\n    return str(random.randint(100000, 999999))\n", 5),
    ("app/t.py", "import random\n\n\ndef generate_password(n):\n    return random.choices('abcdef', k=n)\n", 5),
    ("src/t.js", "function sessionToken() {\n  return Math.random().toString(36).slice(2);\n}\nmodule.exports = { sessionToken };\n", 2),
    ("src/t.ts", "export const createApiKey = (): string => {\n  return Math.random().toString(36);\n};\n", 2),
    ("a.go", 'package a\n\nimport "math/rand"\n\nfunc NewToken() int64 {\n\treturn rand.Int63()\n}\n', 6),
])
def test_a_weak_random_call_in_a_function_named_for_a_secret_is_reported(repo, path, text, line):
    assert levels(repo, path, text, "security.weak_crypto") == [[(line, "warn")]] * 2


@pytest.mark.parametrize("path, text", [
    ("app/t.py", "import random\n\n\ndef sample_tokens(rows, n):\n    return random.choices(rows, k=n)\n"),
    ("app/t.py", "import random\n\n\ndef generate_next_token(weights):\n    return random.choices(range(9), weights)\n"),
    ("app/t.py", "import random\n\n\ndef retry_delay(attempt):\n    return attempt + random.random()\n"),
    ("app/t.py", "import secrets\n\n\ndef make_otp():\n    return secrets.randbelow(1000000)\n"),
    ("app/t.py", "import random\n\n\ndef make_token():\n    return 1\n\n\ndef roll():\n    return random.randint(1, 6)\n"),
    ("src/t.js", "function newToken() {\n  return 1;\n}\nfunction roll() {\n  return Math.random();\n}\nmodule.exports = { newToken, roll };\n"),
    ("a.go", 'package a\n\nimport "crypto/rand"\n\nfunc NewToken(b []byte) {\n\trand.Read(b)\n}\n'),
])
def test_a_random_call_that_makes_no_secret_is_accepted(repo, path, text):
    assert levels(repo, path, text, "security.weak_crypto") == [[], []]


# ------------------------------------------------------------------------------------------------ ci.secret_echo

def wf(step, top="", job=""):
    return f"on: push\n{top}jobs:\n  t:\n    runs-on: ubuntu-latest\n{job}    steps:\n      - name: x\n{step}"


SECRET = "${{ secrets.DEPLOY }}"


@pytest.mark.parametrize("text", [
    wf(f"        env:\n          VALUE: {SECRET}\n        run: echo \"$VALUE\"\n"),
    wf(f"        env:\n          VALUE: {SECRET}\n        run: |\n          set -e\n          printf '%s' \"${{VALUE}}\"\n"),
    wf("        run: echo $VALUE\n", top=f"env:\n  VALUE: {SECRET}\n"),
    wf("        run: printenv VALUE\n", job=f"    env:\n      VALUE: {SECRET}\n"),
    wf(f"        run: echo \"{SECRET}\" | base64\n"),
    wf(f"        run: echo \"{SECRET}\" | rev | base64 -w0\n"),
])
def test_a_secret_printed_through_env_or_an_encoder_is_reported(repo, text):
    line = next(i for i, ln in enumerate(text.splitlines(), 1) if any(w in ln for w in ("echo", "printf", "printenv")))
    person, agent = levels(repo, ".github/workflows/a.yml", text, "ci.secret_echo")
    assert person == agent == [(line, "fix")]


@pytest.mark.parametrize("text", [
    wf(f"        env:\n          VALUE: {SECRET}\n        run: ./deploy.sh\n"),
    wf(f"        env:\n          VALUE: {SECRET}\n        run: echo \"$VALUE\" | docker login -u x --password-stdin\n"),
    wf(f"        env:\n          VALUE: {SECRET}\n        run: echo \"$VALUE\" | base64 -d > key.json\n"),
    wf(f"        env:\n          VALUE: {SECRET}\n        run: echo '$VALUE'\n"),
    wf("        env:\n          VALUE: ${{ github.sha }}\n        run: echo \"$VALUE\"\n"),
    wf(f"        env:\n          VALUE: {SECRET}\n        run: ./deploy.sh\n      - name: y\n        run: echo \"$VALUE\"\n"),
])
def test_a_secret_that_does_not_reach_the_log_is_accepted(repo, text):
    assert levels(repo, ".github/workflows/a.yml", text, "ci.secret_echo") == [[], []]


# ------------------------------------------------------------------------------------------------ docker.secret_in_layer

@pytest.mark.parametrize("body, line", [
    ("ARG NPM_TOKEN\nENV NPM_TOKEN=$NPM_TOKEN\n", 3),
    ("ARG NPM_TOKEN\nENV REGISTRY_AUTH=${NPM_TOKEN}\n", 3),
    ("ARG NPM_TOKEN\nRUN echo \"//r.example.org/:_authToken=${NPM_TOKEN}\" > .npmrc && npm ci\n", 3),
    ("COPY id_rsa /root/.ssh/id_rsa\n", 2),
    ("COPY certs/server.key /etc/tls/\n", 2),
    ("COPY .netrc /root/\n", 2),
    (f"RUN export API_TOKEN={VALUE} && ./install.sh\n", 2),
    (f"RUN API_TOKEN={VALUE} ./install.sh\n", 2),
])
def test_a_secret_kept_in_the_image_is_reported(repo, body, line):
    assert levels(repo, "Dockerfile", "FROM node:22-slim\n" + body, "docker.secret_in_layer") == [[(line, "fix")]] * 2


@pytest.mark.parametrize("body", [
    "ARG VERSION\nENV VERSION=$VERSION\n",
    "RUN --mount=type=secret,id=npm,env=NPM_TOKEN npm ci\n",
    "ARG NPM_TOKEN\nRUN npm ci\nFROM node:22-slim\nCOPY --from=0 /app /app\n",
    "ARG NPM_TOKEN\nRUN echo $NPM_TOKEN > .npmrc && npm ci\nFROM node:22-slim\nCOPY --from=0 /app /app\n",
    "COPY id_rsa.pub /root/.ssh/authorized_keys\n",
    "COPY certs/ca.pem /etc/ssl/\n",
    "RUN export API_TOKEN=$(cat /run/secrets/t) && ./install.sh\n",
])
def test_a_layer_without_a_secret_is_accepted(repo, body):
    assert levels(repo, "Dockerfile", "FROM node:22-slim\n" + body, "docker.secret_in_layer") == [[], []]


# ------------------------------------------------------------------------------------------------ secrets.generic

@pytest.mark.parametrize("path, text", [
    ("src/main.rs", f'const API_KEY: &str = "{VALUE}";\n'),
    ("src/a.ts", f'const apiKey: string = "{VALUE}";\nexport {{ apiKey }};\n'),
    ("app/a.py", f'DB_PASSWORD: str = "{VALUE}"\n'),
    ("a.go", f'package a\n\nconst apiKey string = "{VALUE}"\n'),
    ("app/a.py", f'import os\n\nKEY = os.getenv("SECRET_KEY", "{VALUE}")\n'),
    ("app/a.py", f'import os\n\nKEY = os.environ.get("DB_PASSWORD", "{VALUE}")\n'),
    ("src/a.js", f"const key = process.env.API_KEY || '{VALUE}';\nmodule.exports = {{ key }};\n"),
    ("src/a.js", f"const key = process.env.API_KEY ?? '{VALUE}';\nmodule.exports = {{ key }};\n"),
    ("app/a.py", f'SIGNING_KEY = "{HEX}"\n'),
    ("src/a.js", f"const encryptionKey = '{HEX}';\nmodule.exports = {{ encryptionKey }};\n"),
    ("app/a.py", f'HEADERS = {{"Authorization": "Bearer {LONG}"}}\n'),
    ("x.sh", f"#!/bin/sh\ncurl -u svc:{VALUE} https://api.example.org/v1\n"),
    ("n.ipynb", json.dumps({"cells": [{"cell_type": "code", "source": [f'api_key = "{LONG}"\n'], "metadata": {}, "outputs": [],
                                       "execution_count": None}], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}, indent=1) + "\n"),
])
def test_a_secret_as_a_typed_constant_a_default_or_a_header_is_reported(repo, path, text):
    person, agent = levels(repo, path, text, "secrets.generic")
    assert [a for _, a in person] == [a for _, a in agent] == ["fix"]
    assert VALUE not in repo.run("check", "--staged", "--offline").stdout


@pytest.mark.parametrize("path, text", [
    ("src/a.ts", 'const passwordLabel: string = "Enter-your-password";\nexport { passwordLabel };\n'),
    ("app/a.py", 'import os\n\nKEY = os.getenv("API_KEY", "your-api-key")\nFILE = os.getenv("TOKEN_FILE", "/run/secrets/token")\n'),
    ("app/a.py", 'import os\n\nKEY = os.getenv("API_KEY", "")\nT = os.environ.get("TOKEN", os.environ.get("OTHER_TOKEN"))\n'),
    ("app/a.py", 'def headers(token):\n    return {"Authorization": f"Bearer {token}"}\n'),
    ("docs/a.md", 'Send `Authorization: Bearer <your-access-token>`.\n'),
    ("x.sh", '#!/bin/sh\ncurl -u "svc:$PASSWORD" https://api.example.org/v1\ncurl -u user:password https://api.example.org\n'),
    ("app/a.py", 'ENCRYPTION_KEY_ID = "alias/billing-main-key-2026"\nPRIMARY_KEY = "customer_id_and_region"\n'),
])
def test_a_label_a_reference_or_a_placeholder_is_accepted(repo, path, text):
    assert levels(repo, path, text, "secrets.generic") == [[], []]


def test_the_arn_of_a_secret_is_information_for_a_person_and_unchanged_for_an_agent(repo):
    arn = "arn:aws:secretsmanager:eu-west-1:" + "123412341234" + ":secret:billing-Ab3xYz"
    person, agent = levels(repo, "app/a.py", f'SECRET_ARN = "{arn}"\n', "secrets.generic")
    assert person in ([], [(1, "pass")]) and agent == [(1, "fix")]


@pytest.mark.parametrize("name", ["password", "passwd", "passphrase", "pass", "pwd", "SECRET", "token", "api_key", "api.key", "apikey", "access-key",
                                  "privatekey", "client_secret", "auth_token", "credential", "credentials", "Bearer"])
def test_the_quick_check_lets_every_credential_word_through(name):
    assert re.fullmatch(aigate.CRED_WORD, name, re.I) and aigate.CRED_GATE.search(f'my_{name} = "x"')
