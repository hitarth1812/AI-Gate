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
    # it decides, but what it decides is a password, a signature or a login
    "decides-a-password": "def build(user, password, verify=True):\n    if verify and not user.check(password):\n        raise PermissionError\n    return user\n\n\ndef run(r):\n    return build(r.user, r.pw, verify=False)\n",
    "decides-a-signature": "import hmac\n\n\n" + BODY + "    if verify and not hmac.compare_digest(path.sig, path.want):\n        raise ValueError\n    return path\n" + CALL,
    "decides-a-checksum": BODY + "    if verify:\n        path.compare_checksum()\n    return path\n" + CALL,
    "its-name-says-so": "def login(path, verify=True):\n    return path if verify else None\n" + CALL.replace("build", "login"),
    "a-parameter-says-so": "def build(path, token=None, verify=True):\n    return path if verify else None\n" + CALL,
    "sets-the-option": "import requests\n\n\n" + BODY + "    opts = {}\n    if not verify:\n        opts['verify'] = False\n    return requests.get(path, **opts)\n" + CALL,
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


# ---- the same switch without a `verify=False` argument

SWITCHES = {
    "session": "import requests\n\ns = requests.Session()\ns.verify = False\n",
    "session-of-self": "from httpx import Client\n\n\nclass A:\n    def __init__(self):\n        self.client = Client()\n        self.client.verify = False\n",
    "imported-in-a-function": "def get(u):\n    import niquests\n    s = niquests.Session()\n    s.verify = False\n    return s.get(u)\n",
    "curl-cffi": "from curl_cffi import requests\n\ns = requests.Session()\ns.verify = False\n",
    "aiohttp-request": "import aiohttp\n\n\nasync def get(s: aiohttp.ClientSession, u):\n    async with s.get(u, ssl=False) as r:\n        return await r.text()\n",
    "aiohttp-connector": "import aiohttp\n\nC = aiohttp.TCPConnector(verify_ssl=False)\n",
}
NO_SWITCH = {
    "an-attribute-of-something-else": "class Job:\n    def __init__(self):\n        self.verify = False\n",
    "switched-on": "import requests\n\ns = requests.Session()\ns.verify = True\n",
    "a-certificate-file": "import requests\n\ns = requests.Session()\ns.verify = '/etc/ca.pem'\n",
    "ssl-of-a-database": "import asyncpg\n\n\nasync def connect():\n    return await asyncpg.connect('localhost', ssl=False)\n",
    "a-module-of-ours-called-requests": "from .requests import Session\n\ns = Session()\ns.verify = False\n",
    "aiohttp-with-a-context": "import aiohttp\n\nC = aiohttp.TCPConnector(ssl=CTX)\n",
}


@pytest.mark.parametrize("name", sorted(SWITCHES))
def test_a_certificate_check_switched_off_on_a_client_is_a_fix_for_everyone(repo, name):
    assert actions(repo, SWITCHES[name]) == {"person": ["fix"], "agent": ["fix"]}


@pytest.mark.parametrize("name", sorted(NO_SWITCH))
def test_another_attribute_or_option_with_that_name_is_quiet(repo, name):
    assert actions(repo, NO_SWITCH[name]) == {"person": [], "agent": []}
