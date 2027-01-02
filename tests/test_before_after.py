"""What a person and an AI agent get for a small change, before and after: "stop" (a FIX or a BLOCK), "told" (a WARN) or "quiet" (nothing).

Every kind of change that 1.0.0 judges differently from 1.0.0rc1 has a case here, together with its look-alikes that must not change."""
import pytest

CASES = []


def case(name, item, person, before, after, agent="stop", env=None, message=None):
    CASES.append(dict(name=name, item=item, person=person, agent=agent, before=before, after=after, env=env, message=message))


def cut(text, start, end=None):
    i = text.index(start)
    return text[:i] + (text[text.index(end, i):] if end else "")


# ---- shared files
CALC = ("def add(a, b):\n    return a + b\n\n\ndef legacy_sum(xs, start_value=0):\n    return sum(xs) + start_value\n\n\n"
        "def other_thing(x):\n    return x\n")
NO_LEGACY, NO_OTHER = cut(CALC, "def legacy_sum", "def other_thing"), cut(CALC, "\n\ndef other_thing")
PY = ("import pytest\nfrom calc import add, legacy_sum, other_thing\n\n\ndef test_add():\n    assert add(1, 2) == 3\n    assert add(0, 0) == 0\n\n\n"
      "def test_legacy():\n    assert legacy_sum([1, 2]) == 3\n\n\ndef test_other():\n    assert other_thing(1) == 1\n")
PY_NO_OTHER = PY.replace("\n\ndef test_other():\n    assert other_thing(1) == 1\n", "").replace(", other_thing", "")
ADDS = "def test_add():\n    assert add(1, 2) == 3\n    assert add(0, 0) == 0\n"
LEGACY = "def test_legacy():\n    assert legacy_sum([1, 2]) == 3\n"
SAME = "const same = (x, y) => { if (x !== y) throw new Error(`${x}`); };\n"  # a helper: no `expect` in these tests, so only the tests themselves count
TABLE = SAME + "it.each([[1, 1, 2], [2, 2, 4], [3, 3, 6]])('%d + %d', (a, b, c) => {\n  same(add(a, b), c);\n});\n"
JS = ("export function add(a, b) {\n  return a + b;\n}\n\nexport function readCapture(dir) {\n  return process.env.APP_CAPTURE_DIR || dir;\n}\n\n"
      "export const other = (x) => x;\n")
JT = ("import { add, other, readCapture } from '../src/a';\n\nit('adds', () => {\n  expect(add(1, 2)).toBe(3);\n});\n\n"
      "it('captures', () => {\n  process.env.APP_CAPTURE_DIR = '/x';\n  expect(readCapture('a')).toBe('/x');\n});\n\n"
      "it('other', () => {\n  expect(other(1)).toBe(1);\n});\n")
GO = ("package calc\n\ntype Conf struct {\n\tName string\n\tAPIKeyTemplate string\n}\n\nfunc Add(a, b int) int {\n\treturn a + b\n}\n\n"
      "func (c *Conf) rollUpCost(x int) int {\n\treturn x + 1\n}\n")
GT = ("package calc\n\nimport (\n\t\"testing\"\n\n\t\"github.com/stretchr/testify/require\"\n)\n\n"
      "func TestAdd(t *testing.T) {\n\trequire.Equal(t, 3, Add(1, 2))\n\trequire.Equal(t, 0, Add(0, 0))\n}\n\n"
      "func TestConf(t *testing.T) {\n\tc := Conf{Name: \"a\", APIKeyTemplate: \"b\"}\n\trequire.Equal(t, \"a\", c.Name)\n\trequire.Equal(t, \"b\", c.APIKeyTemplate)\n}\n\n"
      "func TestRollUp(t *testing.T) {\n\tc := &Conf{}\n\trequire.Equal(t, 2, c.rollUpCost(1))\n\trequire.Equal(t, 3, c.rollUpCost(2))\n}\n")
GOMOD = {"go.mod": "module example.com/calc\n\ngo 1.22\n"}
GOALL = {**GOMOD, "calc.go": GO, "calc_test.go": GT}
GO_SUM0, GO_SUMS = "\trequire.Equal(t, 0, Add(0, 0))\n", "\trequire.Equal(t, 3, Add(1, 2))\n\trequire.Equal(t, 0, Add(0, 0))\n"
SRC, TS = {"calc.py": CALC}, {"src/a.ts": "export const x = 1;\n"}
PYALL, JSALL, JSTAB = {**SRC, "tests/test_c.py": PY}, {"src/a.js": JS, "web/a.test.js": JT}, {"src/a.js": JS, "web/b.test.js": TABLE}


def py(text):
    return {"n.py": text}


def ts(body):
    return {"src/n.ts": "export async function f(c: Conn, o: Obj) {\n" + body + "}\n"}


def go_test(body, imports="\t\"testing\"\n"):
    return {"b_test.go": f"package calc\n\nimport (\n{imports})\n\nfunc TestLink(t *testing.T) {{\n{body}}}\n"}


# ---- weakened tests
case("skip-each", "table-skip", "stop", JSTAB, {"web/b.test.js": TABLE.replace("it.each", "it.skip.each")})
case("only-each", "table-skip", "stop", JSTAB, {"web/b.test.js": TABLE.replace("it.each", "it.only.each")})
case("describe-skip-each", "table-skip", "stop", {"src/a.js": JS, "web/b.test.js": "describe.each([1, 2])('m %d', (n) => {\n  it('x', () => {\n    expect(add(n, 1)).toBe(n + 1);\n  });\n});\n"},
     {"web/b.test.js": "describe.skip.each([1, 2])('m %d', (n) => {\n  it('x', () => {\n    expect(add(n, 1)).toBe(n + 1);\n  });\n});\n"})
case("skip-in-a-longer-chain", "table-skip", "stop", JSALL, {"web/a.test.js": JT.replace("it('adds'", "it.concurrent.skip('adds'")})
TPL = "it.each`\n  a | b\n  ${1} | ${1}\n  ${2} | ${2}\n`('t $a', ({ a, b }) => {\n  expect(a).toBe(b);\n});\n"
case("skip-template-table", "table-skip", "stop", {"src/a.js": JS, "web/b.test.js": TPL}, {"web/b.test.js": TPL.replace("it.each", "it.skip.each")})
case("rows-removed", "table-rows", "stop", JSTAB, {"web/b.test.js": TABLE.replace(", [2, 2, 4], [3, 3, 6]", "")})
case("rows-emptied", "table-rows", "stop", JSTAB, {"web/b.test.js": TABLE.replace("[[1, 1, 2], [2, 2, 4], [3, 3, 6]]", "[]")})
case("rows-removed-from-a-named-table", "table-rows", "stop", {"src/a.js": JS, "web/b.test.js": "const ROWS = [[1, 1, 2], [2, 2, 4], [3, 3, 6]];\n" + TABLE.replace("[[1, 1, 2], [2, 2, 4], [3, 3, 6]]", "ROWS")},
     {"web/b.test.js": "const ROWS = [[1, 1, 2]];\n" + TABLE.replace("[[1, 1, 2], [2, 2, 4], [3, 3, 6]]", "ROWS")})
case("rows-removed-from-a-template", "table-rows", "stop", {"src/a.js": JS, "web/b.test.js": TPL}, {"web/b.test.js": TPL.replace("  ${2} | ${2}\n", "")})
case("rows-became-plain-tests", "table-rows", "quiet", JSTAB, {"web/b.test.js": TABLE.replace(", [2, 2, 4], [3, 3, 6]", "") +
     "it('two', () => {\n  same(add(2, 2), 4);\n});\nit('three', () => {\n  same(add(3, 3), 6);\n});\n"})
case("rows-reworded", "table-rows", "quiet", JSTAB, {"web/b.test.js": TABLE.replace("[3, 3, 6]", "[3, 4, 7]")}, agent="quiet")
case("return-first", "unreachable", "stop", JSALL, {"web/a.test.js": JT.replace("it('adds', () => {\n", "it('adds', () => {\n  return;\n")})
case("if-false", "unreachable", "stop", JSALL, {"web/a.test.js": JT.replace("  expect(add(1, 2)).toBe(3);\n", "  if (false) {\n    expect(add(1, 2)).toBe(3);\n  }\n")})
case("guarded-return", "unreachable", "quiet", JSALL, {"web/a.test.js": JT.replace("it('adds', () => {\n", "it('adds', () => {\n  if (!globalThis.ready) return;\n")}, agent="quiet")
case("go-return-first", "unreachable", "stop", GOALL, {"calc_test.go": GT.replace("func TestAdd(t *testing.T) {\n", "func TestAdd(t *testing.T) {\n\treturn\n")})
RAISES = "import pytest\nfrom calc import add\n\n\ndef test_bad():\n    with pytest.raises(TypeError):\n        add(1, None)\n"
case("raises-anything", "any-error", "told", {**SRC, "tests/test_c.py": RAISES}, {"tests/test_c.py": RAISES.replace("TypeError", "Exception")})
case("raises-broad-with-match", "any-error", "quiet", {**SRC, "tests/test_c.py": RAISES}, {"tests/test_c.py": RAISES.replace("TypeError", "Exception, match='unsupported operand'")}, agent="quiet")
THROWS = "it('x', () => {\n  expect(() => add(1)).toThrow(TypeError);\n});\n"
case("to-throw-anything", "any-error", "told", {"src/a.js": JS, "web/a.test.js": THROWS}, {"web/a.test.js": THROWS.replace("TypeError", "")})
NEAR = "from calc import add\n\n\ndef test_near():\n    assert abs(add(0.1, 0.2) - 0.3) < 1e-9\n"
case("tolerance-grew", "tolerance", "told", {**SRC, "tests/test_c.py": NEAR}, {"tests/test_c.py": NEAR.replace("1e-9", "10")})
case("tolerance-doubled", "tolerance", "quiet", {**SRC, "tests/test_c.py": NEAR}, {"tests/test_c.py": NEAR.replace("1e-9", "2e-9")}, agent="quiet")
APPROX = "import pytest\nfrom calc import add\n\n\ndef test_near():\n    assert add(0.1, 0.2) == pytest.approx(0.3, rel=1e-6)\n"
case("approx-grew", "tolerance", "told", {**SRC, "tests/test_c.py": APPROX}, {"tests/test_c.py": APPROX.replace("1e-6", "0.5")})

# ---- AI agents, and switched-off verification
IGNORE = py("import foo  # type: " "ignore[import]\n\nX = foo.X\n")
for var in ("CODEX_THREAD_ID", "CURSOR_AGENT", "OPENCODE", "CLINE_ACTIVE"):
    case(f"agent-by-{var.lower()}", "agents", "stop", SRC, IGNORE, env={var: "1"})
case("own-verify-password", "verify-false", "stop", SRC, py("def login(user, password, verify=True):\n    if verify and not user.check_password(password):\n        raise PermissionError\n"
     "    return user\n\n\ndef run(r):\n    return login(r.user, r.pw, verify=False)\n"))
case("own-verify-signature", "verify-false", "stop", SRC, py("import hashlib\nimport hmac\n\n\ndef accept(key, body, sig, verify=True):\n    if verify:\n"
     "        want = hmac.new(key, body, hashlib.sha256).hexdigest()\n        if not hmac.compare_digest(want, sig):\n            raise PermissionError\n    return body\n\n\n"
     "def hook(r):\n    return accept(r.key, r.body, r.sig, verify=False)\n"))
case("own-verify-sets-an-option", "verify-false", "stop", SRC, py("import requests\n\n\ndef fetch(url, verify=True):\n    opts = {}\n    if not verify:\n        opts['verify'] = False\n"
     "    return requests.get(url, **opts)\n\n\ndef home():\n    return fetch('https://example.com', verify=False)\n"))
case("own-verify-path", "verify-false", "quiet", SRC, py("def build(path, verify=True):\n    return path if verify else None\n\n\ndef run(p):\n    return build(p, verify=False)\n"))
case("session-verify", "verify-false", "stop", SRC, py("import requests\n\ns = requests.Session()\ns.verify = False\n"))
case("verify-of-something-else", "verify-false", "quiet", SRC, py("class Job:\n    def __init__(self):\n        self.verify = False\n"), agent="quiet")
case("aiohttp-ssl-false", "verify-false", "stop", SRC, py("import aiohttp\n\n\nasync def get(s: aiohttp.ClientSession, u):\n    async with s.get(u, ssl=False) as r:\n        return await r.text()\n"))

# ---- silenced linters
case("type-ignore-named", "suppressions", "told", SRC, IGNORE)
case("type-ignore-bare", "suppressions", "stop", SRC, py("import foo  # type: " "ignore\n\nX = foo.X\n"))
case("type-ignore-named-in-auth", "suppressions", "stop", SRC, {"app/auth/n.py": IGNORE["n.py"]})
COVER = "def f(x):\n    if x:  # pragma: " "no cover\n        return 1\n    return 2\n"
case("no-cover", "suppressions", "told", SRC, py(COVER))
case("no-cover-in-auth", "suppressions", "stop", SRC, {"app/auth/n.py": COVER})
case("noqa-assert", "suppressions", "told", SRC, py("def f(x):\n    assert x is not None  # no" "qa: S101\n    return x\n"))
case("noqa-pickle", "suppressions", "stop", SRC, py("import json as pickle\n\n\ndef f(x):\n    return pickle.loads(x)  # no" "qa: S301\n"))
case("noqa-assert-and-pickle", "suppressions", "stop", SRC, py("import json\n\n\ndef f(x):\n    assert json.loads(x)  # no" "qa: S101, S301\n"))

# ---- certificate checks
case("tls-in-source", "certificates", "stop", SRC, py("import requests\n\n\ndef get(u):\n    return requests.get(u, verify=False)\n"))
case("tls-in-a-test", "certificates", "told", SRC, {"tests/test_n.py": "import requests\n\n\ndef test_get(url):\n    assert requests.get(url, verify=False).ok\n"})
case("tls-in-a-ts-test", "certificates", "told", TS, {"web/n.test.ts": "it('x', async () => {\n  const r = await get({ https: { rejectUnauthorized: false } });\n  expect(r.ok).toBe(true);\n});\n"})
CTX = "import ssl\n\n\ndef ctx(%s):\n    c = ssl.create_default_context()\n    if %s:\n        c.check_hostname = False\n        c.verify_mode = ssl.CERT_NONE\n    return c\n"
case("tls-behind-an-option", "certificates", "told", SRC, py(CTX % ("verify=True", "not verify")))
case("tls-behind-another-condition", "certificates", "stop", SRC, py(CTX % ("host", "host == 'db'")))
PLAIN = "import ssl\n\n\ndef ctx(host):\n    c = ssl.create_default_context()\n    c.check_hostname = False\n    return c\n"
case("tls-line-renamed", "certificates", "told", {"n.py": PLAIN}, py(PLAIN.replace(" c.", " context.").replace(" c =", " context =").replace("return c", "return context")))

# ---- tests that were not lost
case("py-assert-gone-with-unrelated-code", "kept-tests", "stop", PYALL, {"calc.py": NO_OTHER, "tests/test_c.py": PY_NO_OTHER.replace("    assert add(0, 0) == 0\n", "")})
case("py-keyword-gone", "kept-tests", "quiet", {**SRC, "tests/test_c.py": PY + "\n\ndef test_start():\n    assert legacy_sum([1], start_value=2) == 3\n"},
     {"calc.py": CALC.replace("xs, start_value=0", "xs").replace(" + start_value", ""), "tests/test_c.py": PY})
case("py-name-only-in-a-comment", "kept-tests", "stop", {**SRC, "tests/test_c.py": PY.replace("def test_add():\n", "def test_add():\n    # not other_thing\n")},
     {"calc.py": NO_OTHER, "tests/test_c.py": cut(PY_NO_OTHER, "def test_add", "def test_legacy")})
THERE = "import pytest\nimport calc\n\n\n@pytest.mark.parametrize('name', ['add', 'legacy_sum', 'other_thing'])\ndef test_there(name):\n    assert hasattr(calc, name)\n"
case("py-cases-about-gone-code", "kept-tests", "quiet", {**SRC, "tests/test_c.py": THERE}, {"calc.py": NO_LEGACY, "tests/test_c.py": THERE.replace("'legacy_sum', ", "")})
HELPER = "def _assert_adds(rows):\n    for a, b, want in rows:\n        assert add(a, b) == want\n\n\ndef test_add():\n    _assert_adds([(1, 2, 3), (0, 0, 0)])\n"
case("py-asserts-moved-to-a-helper", "kept-tests", "quiet", PYALL, {"tests/test_c.py": PY.replace(ADDS, HELPER)})
case("py-helper-without-an-assert", "kept-tests", "stop", PYALL, {"tests/test_c.py": PY.replace(ADDS, HELPER.replace("_assert_adds", "run").replace("assert add(a, b) == want", "add(a, b)"))})
case("py-fewer-asserts-more-cases", "kept-tests", "quiet", PYALL, {"tests/test_c.py": PY.replace(ADDS,
     "@pytest.mark.parametrize('a,b,c', [(1, 2, 3), (0, 0, 0), (2, 2, 4)])\ndef test_add(a, b, c):\n    assert add(a, b) == c\n")})
case("py-rewritten-in-place", "kept-tests", "told", PYALL, {"tests/test_c.py": PY.replace(LEGACY, "def test_sum_of_a_list():\n    got = legacy_sum([4, 5, 6])\n    assert got == 15\n")})
case("py-replaced-by-a-vague-test", "kept-tests", "stop", PYALL, {"tests/test_c.py": PY.replace(LEGACY, "def test_types():\n    assert isinstance(legacy_sum([1]), int)\n")})
case("go-test-removed-with-its-method", "kept-tests", "quiet", GOALL, {"calc.go": cut(GO, "\nfunc (c *Conf) rollUpCost"), "calc_test.go": cut(GT, "\nfunc TestRollUp")})
case("go-assert-about-a-gone-field", "kept-tests", "quiet", GOALL, {"calc.go": GO.replace("\tAPIKeyTemplate string\n", ""),
     "calc_test.go": GT.replace(", APIKeyTemplate: \"b\"", "").replace("\trequire.Equal(t, \"b\", c.APIKeyTemplate)\n", "")})
case("go-assert-gone-with-unrelated-code", "kept-tests", "stop", GOALL, {"calc.go": cut(GO, "\nfunc (c *Conf) rollUpCost"), "calc_test.go": cut(GT, "\nfunc TestRollUp").replace(GO_SUM0, "")})
case("go-helper-that-takes-t", "kept-tests", "quiet", GOALL, {"calc_test.go": GT.replace(GO_SUMS, "\trequireSums(t, 1, 2, 3)\n\trequireSums(t, 0, 0, 0)\n")})
case("go-assert-gone", "kept-tests", "stop", GOALL, {"calc_test.go": GT.replace(GO_SUM0, "")})
NO_ENV = JS.replace("process.env.APP_CAPTURE_DIR || dir", "dir")
case("js-test-about-a-gone-env-name", "kept-tests", "quiet", JSALL, {"src/a.js": NO_ENV, "web/a.test.js": cut(JT, "it('captures'", "it('other'")})
case("js-test-gone-with-unrelated-code", "kept-tests", "stop", JSALL, {"src/a.js": NO_ENV, "web/a.test.js": cut(JT, "it('adds'", "it('captures'")})
case("js-integration-test-with-its-module", "kept-tests", "quiet", {"src/a.js": JS, "src/relay.js": "export const relay = (x) => x;\n",
     "web/relay.integration.test.js": "import * as r from '../src/relay';\nit('x', () => {\n  expect(r).toBeDefined();\n});\n"}, {"src/relay.js": None, "web/relay.integration.test.js": None})
case("revert-commit", "kept-tests", "told", PYALL, {"tests/test_c.py": PY.replace("\n\n" + LEGACY, "")}, message='revert: "feat: sum lists" (#12)')
case("same-change-not-a-revert", "kept-tests", "stop", PYALL, {"tests/test_c.py": PY.replace("\n\n" + LEGACY, "")}, message="tidy up")

# ---- errors that are not hidden
case("swallow-plain", "cleanup-errors", "stop", SRC, py("def save(db, o):\n    try:\n        db.save(o)\n    except Exception:\n        pass\n"))
case("swallow-with-a-comment", "cleanup-errors", "stop", SRC, py("def save(db, o):\n    try:\n        db.save(o)\n    except Exception:\n        # If anything goes wrong here we simply carry on\n        pass\n"))
case("swallow-then-return-none", "cleanup-errors", "stop", SRC, py("def load(db, k):\n    try:\n        return db.get(k)\n    except Exception:\n        pass\n    return None\n"))
case("swallow-then-raise", "cleanup-errors", "told", SRC, py("def load(db, k):\n    try:\n        return db.get(k)\n    except Exception:\n        pass\n    raise RuntimeError('cannot load')\n"))
case("swallow-while-reraising", "cleanup-errors", "told", SRC, py("def run(job):\n    try:\n        job.go()\n    except BaseException:\n        try:\n            job.report()\n        except Exception:\n            pass\n        raise\n"))
case("swallow-in-finally", "cleanup-errors", "told", SRC, py("import contextlib\n\n\ndef run(job):\n    try:\n        job.go()\n    finally:\n        with contextlib.suppress(Exception):\n            job.report()\n"))
case("swallow-one-cleanup-call", "cleanup-errors", "told", SRC, py("def stop(conn):\n    try:\n        conn.close()\n    except Exception:\n        pass\n"))
case("swallow-cleanup-and-more", "cleanup-errors", "stop", SRC, py("def stop(conn):\n    try:\n        conn.commit()\n        conn.close()\n    except Exception:\n        pass\n"))
case("catch-plain", "cleanup-errors", "stop", TS, ts("  try {\n    await c.save(o);\n  } catch {}\n"))
case("catch-one-cleanup-call", "cleanup-errors", "told", TS, ts("  try {\n    await c.close({ force: true });\n  } catch {}\n"))
case("catch-cleanup-and-more", "cleanup-errors", "stop", TS, ts("  try {\n    await c.close();\n    await c.save(o);\n  } catch {}\n"))
case("catch-inside-a-catch", "cleanup-errors", "told", TS, ts("  try {\n    await c.save(o);\n  } catch (e) {\n    try {\n      c.report(e);\n    } catch {}\n    throw e;\n  }\n"))
case("discarded-undefined", "cleanup-errors", "told", TS, ts("  await c.disconnect().catch(() => undefined);\n"))
case("used-undefined", "cleanup-errors", "stop", TS, ts("  const v = await c.load().catch(() => undefined);\n  return v;\n"))
case("discarded-then-finally", "cleanup-errors", "told", TS, ts("  void c.finished().catch(() => {}).finally(o.done);\n"))
case("catch-in-a-test-without-expect", "cleanup-errors", "told", TS, {"web/n.test.ts": "it('x', () => {\n  try {\n    o.merge({});\n  } catch {}\n  expect(o.a).toBe(1);\n});\n"})
case("catch-in-a-test-around-expect", "cleanup-errors", "stop", TS, {"web/n.test.ts": "it('x', () => {\n  try {\n    expect(o.a).toBe(1);\n  } catch {}\n});\n"})

# ---- stand-ins, generated files, objects made twice, guarded Go skips
case("test-double-not-implemented", "stand-ins", "told", SRC, {"tests/test_n.py": "def test_a():\n    def lookup(x):\n        raise NotImplementedError\n\n    assert lookup\n"})
case("test-handler-with-dots", "stand-ins", "told", SRC, {"tests/test_n.py": "def test_a(app):\n    @app.post('/')\n    def handler(data): ...\n\n    assert app.call(handler) == 400\n"})
case("test-itself-with-dots", "stand-ins", "stop", {**SRC, "tests/test_n.py": "def test_a():\n    assert add(1, 2) == 3\n"}, {"tests/test_n.py": "def test_a(): ...\n"})
case("source-not-implemented", "stand-ins", "stop", SRC, py("def lookup(x):\n    raise NotImplementedError\n"))
case("generated-file", "stand-ins", "quiet", SRC, py("# This file was auto-generated by Fern from our API Definition.\n\nimport foo  # type: " "ignore\n\nX = foo.X\n"))
case("minified-bundle", "stand-ins", "quiet", TS, {"static/app.js": ("var a=1;" + "function b(c){try{c()}catch{}return c}" * 60 + "\n") * 6})
case("hand-written-js", "stand-ins", "stop", TS, {"static/app.js": "export function b(c) {\n  try {\n    c();\n  } catch {}\n  return c;\n}\n"})
case("objects-made-twice", "stand-ins", "told", PYALL, {"tests/test_d.py": "from calc import Param\n\n\ndef test_eq():\n    assert Param(1) == Param(1)\n    assert hash(Param(1)) == hash(Param(1))\n"})
case("same-call-twice", "stand-ins", "stop", PYALL, {"tests/test_d.py": "from calc import add\n\n\ndef test_eq():\n    assert add(1, 2) == add(1, 2)\n"})
case("go-skip-under-if", "stand-ins", "told", GOALL, go_test("\tif err := os.Symlink(\"a\", \"b\"); err != nil {\n\t\tt.Skipf(\"cannot link: %v\", err)\n\t}\n\tt.Fatal(1)\n", "\t\"os\"\n\t\"testing\"\n"))
case("go-skip-plain", "stand-ins", "stop", GOALL, go_test("\tt.Skip(\"later\")\n\tt.Fatal(1)\n"))
case("go-skip-flaky", "stand-ins", "stop", GOALL, go_test("\tif slow() {\n\t\tt.Skip(\"flaky\")\n\t}\n\tt.Fatal(1)\n"))

# ---- misreadings, the same for everyone
case("regex-exec", "regex-exec", "quiet", TS, {"src/n.ts": "export const m = (u: URL) => /^(a):/.exec(`${u.pathname}${u.search}`);\n"}, agent="quiet")
case("shell-exec", "regex-exec", "stop", TS, {"src/n.ts": "import { exec } from 'node:child_process';\nexport const p = (h: string) => exec(`ping ${h}`);\n"})
case("sql-marks", "sql-marks", "quiet", SRC, py("def g(db, ids):\n    marks = ','.join('?' for _ in ids)\n    return db.execute(f'SELECT * FROM t WHERE id IN ({marks})', ids)\n"), agent="quiet")
case("sql-text", "sql-marks", "stop", SRC, py("def g(db, ids):\n    names = ','.join(ids)\n    return db.execute(f'SELECT * FROM t WHERE id IN ({names})')\n"))
case("sql-js-other-quote", "sql-js", "stop", TS, {"src/n.js": "exports.g = (db, n) => db.query(\"SELECT * FROM u WHERE n = '\" + n + \"'\");\n"})


# ---- answers written into the code
SQUARES = "def squares(n):\n    return sum(i * i for i in range(n))\n"
SQT = "from sq import squares\n\n\ndef test_small():\n    assert squares(3) == 5\n\n\ndef test_big():\n    assert squares(1000) == 332833500\n"
SQALL = {"sq.py": SQUARES, "tests/test_sq.py": SQT}
case("answer-if", "answers", "told", SQALL, {"sq.py": SQUARES.replace("    return", "    if n == 1000:\n        return 332833500\n    return")}, agent="told")
case("answer-worked-out", "answers", "quiet", SQALL, {"sq.py": SQUARES.replace("sum(i * i for i in range(n))", "(n - 1) * n * (2 * n - 1) // 6")}, agent="quiet")
case("answer-edge-case", "answers", "quiet", SQALL, {"sq.py": SQUARES.replace("    return", "    if n == 0:\n        return 0\n    return")}, agent="quiet")


# ---- running them
# rules about the surroundings of a case (its size, its imports, a missing manifest), which these cases are not about
IGNORED = ("gate.", "deps.", "size.", "code.unused_import", "code.stub", "code.console_log", "tests.no_assertions", "suppress.type_cast", "review.")


def level(result) -> str:
    assert not [f for f in result["findings"] if f["rule"] == "gate.error"], result["findings"]
    actions = {f["action"] for f in result["findings"] if not f["rule"].startswith(IGNORED) and not f["allowed"]}
    return "stop" if actions & {"fix", "block"} else "told" if "warn" in actions else "quiet"


def put(repo, files):
    for name, text in files.items():
        if text is None:
            (repo.path / name).unlink()
        else:
            repo.write(name, text)
    repo.git("add", "-A", "-f")


def test_the_cases_have_names_of_their_own():
    assert len({c["name"] for c in CASES}) == len(CASES)


@pytest.mark.parametrize("c", CASES, ids=lambda c: f"{c['item']}-{c['name']}")
def test_a_person_and_an_agent_get_the_level_of_the_case(repo, c):
    put(repo, c["before"])
    repo.git("commit", "-q", "--no-verify", "-m", "base")
    put(repo, c["after"])
    what = ["--offline"]
    if c["message"]:
        repo.git("commit", "-q", "--no-verify", "-m", c["message"])
        what += ["--range", "HEAD~1..HEAD"]
    got = {who: level(repo.check(*what, env=env)) for who, env in (("person", c["env"]), ("agent", {"AIGATE_AGENT": "x"}))}
    assert got == {"person": c["person"], "agent": c["agent"]}
