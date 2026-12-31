"""security.verification_disabled: `verify=False` on a function of the same file that only decides something with it is not disabled
TLS. That is quiet for a person only; wherever the value may reach a request, and for an AI agent always, the finding stays."""
import pytest

from conftest import aigate, find
from test_review_api import AGENT

RULE = "security.verification_disabled"
CALL = "\n\ndef run(p):\n    return build(p, verify=False)\n"
OWN = "def build(path, verify=True):\n    return path if verify else None\n"


def actions(repo, text, path="app/b.py"):
    repo.write(path, text)
    repo.add()
    out = {}
    for who, env in (("person", None), ("agent", AGENT)):
        got = repo.check("--offline", env=env)
        assert not find(got, "gate.error"), got["findings"]
        out[who] = [f["action"] for f in find(got, RULE) if f["action"] != "pass"]
    return out


QUIET = {
    "conditional-expression": OWN + CALL,
    "if": "def build(path, verify=True):\n    if not verify:\n        return None\n    return path.stat()\n" + CALL,
    "assert-and-compare": "def build(path, *, verify: bool = True):\n    assert verify in (True, False)\n    while verify is True and path:\n        path = path[1:]\n    return path\n" + CALL,
    "async": "async def build(path, verify=True):\n    if verify and path:\n        check(path)\n    return path\n\n\nasync def run(p):\n    return await build(p, verify=False)\n",
    "called-before-it-is-defined": "def run(p):\n    return build(p, verify=False)\n\n\n" + OWN,
}


@pytest.mark.parametrize("name", sorted(QUIET))
def test_a_function_of_this_file_that_only_decides_with_verify_is_quiet_for_a_person_only(repo, name):
    assert actions(repo, QUIET[name]) == {"person": [], "agent": ["fix"]}


BODY = "def build(path, verify=True):\n"
LOUD = {
    # the value reaches something else
    "wrapper": "import requests\n\n\ndef build(u, verify=True):\n    return requests.get(u, verify=verify)\n" + CALL,
    "positional": BODY + "    return send(path, verify)\n" + CALL,
    "assignment": BODY + "    flag = verify\n    return send(path, flag)\n" + CALL,
    "attribute": BODY + "    path.verify = verify\n    return path\n" + CALL,
    "walrus": BODY + "    if (flag := verify):\n        return flag\n    return path\n" + CALL,
    "dict": BODY + "    return send(path, **{'verify': verify})\n" + CALL,
    "list": BODY + "    return [path, verify]\n" + CALL,
    "returned": BODY + "    return verify\n" + CALL,
    "returned-by-and": BODY + "    return verify and path\n" + CALL,
    "chosen-value": BODY + "    return send(path, verify if path else None)\n" + CALL,
    "locals": BODY + "    if verify:\n        pass\n    return send(**locals())\n" + CALL,
    "vars": BODY + "    return send(vars())\n" + CALL,
    "closure": BODY + "    def inner():\n        return 1 if verify else 2\n    return inner\n" + CALL,
    "lambda": BODY + "    return lambda: 1 if verify else 2\n" + CALL,
    "comprehension": BODY + "    return [p for p in path if verify]\n" + CALL,
    "f-string": BODY + "    return f'{path}?verify={verify}'\n" + CALL,
    "changed-inside": BODY + "    verify = verify or path\n    return path\n" + CALL,
    # it decides, but what it decides is TLS
    "decides-the-context": "import ssl\n\n\n" + BODY + "    ctx = ssl.create_default_context()\n    if not verify:\n        ctx.check_hostname = path\n    return ctx\n" + CALL,
    "decides-a-flag": BODY + "    args = ['curl', path]\n    if not verify:\n        args.append('--insecure')\n    return args\n" + CALL,
    "decides-an-attribute": BODY + "    if not verify:\n        path.verify = 0\n    return path\n" + CALL,
    # it is not certain which function is called
    "two-definitions": OWN + "\n\n" + OWN + CALL,
    "imported-later": OWN + "\n\nfrom other import build\n" + CALL,
    "star-import": "from other import *\n\n\n" + OWN + CALL,
    "assigned-later": OWN + "\n\nbuild = wrap(build)\n" + CALL,
    "decorated": "@wrap\n" + OWN + CALL,
    "parameter-of-the-caller": OWN + "\n\ndef run(p, build):\n    return build(p, verify=False)\n",
    "not-at-module-level": "def outer(p):\n    def build(path, verify=True):\n        return path if verify else None\n    return build(p, verify=False)\n",
    "under-an-if": "if FAST:\n    def build(path, verify=True):\n        return path if verify else None\n" + CALL,
    "no-such-parameter": "def build(path, **options):\n    return path\n" + CALL,
    "imported": "from other import build\n" + CALL,
    "method": "class A:\n    def build(self, path, verify=True):\n        return path if verify else None\n\n    def run(self, p):\n        return self.build(p, verify=False)\n",
    # the calls the rule is for
    "requests": "import requests\n\n\ndef run(u):\n    return requests.get(u, verify=False)\n",
    "httpx": "import httpx\n\n\ndef run():\n    return httpx.Client(verify=False)\n",
    "session": "def run(session, u):\n    return session.get(u, verify=False)\n",
    "jwt": "import jwt\n\n\ndef run(t):\n    return jwt.decode(t, verify=False)\n",
}


@pytest.mark.parametrize("name", sorted(LOUD))
def test_everything_else_stays_a_fix_for_everyone(repo, name):
    assert actions(repo, LOUD[name]) == {"person": ["fix"], "agent": ["fix"]}


def test_the_file_is_read_once_however_many_calls_it_has(repo, monkeypatch):
    calls = "".join(f"\n\ndef run{i}(p):\n    return build(p, verify=False)\n" for i in range(60))
    repo.write("app/b.py", OWN + calls)
    repo.add()
    found, whole, walk = aigate.Repo.discover(str(repo.path)), [], aigate.ast.walk
    monkeypatch.setattr(aigate.ast, "walk", lambda node: whole.append(isinstance(node, aigate.ast.Module)) or walk(node))
    ctx = aigate.Context(found, aigate.load_config(found, "worktree"), aigate.collect_changes(found, "HEAD", None), mode="staged",
                         base="HEAD", head=None, provenance=("human", "test"), registry=None)
    got = [f for f in aigate.check_python(ctx) if f.rule == RULE]
    assert len(got) == 60 and {f.human for f in got} == {"off"}
    assert sum(whole) < 10
