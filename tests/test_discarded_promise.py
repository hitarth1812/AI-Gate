"""code.swallowed_exception: `.catch(() => {})` on a promise whose result nobody uses (a statement of its own, `await`, `void`) is a
cleanup call: a warning for a person. Everywhere else, and for an AI agent always, it stays a FIX."""
import pytest

from conftest import find
from test_review_api import AGENT

BASE = "export const x = 1;\n"


def actions(repo, body, path="src/w.ts", whole=False):
    repo.write(path, BASE)
    repo.commit("base")
    repo.write(path, body if whole else BASE + "export async function run(reader: any, p: any, xs: any[]) {\n" + body + "}\n")
    repo.add()
    out = {}
    for who, env in (("person", None), ("agent", AGENT)):
        got = repo.check("--offline", env=env)
        assert not find(got, "gate.error"), got["findings"]
        out[who] = [f["action"] for f in find(got, "code.swallowed_exception")]
    return out


DISCARDED = {
    "await": "  await reader.cancel().catch(() => {});\n",
    "void-over-lines": "  void reader.notification({\n    method: 'a',\n    items: [1, 2],\n  }).catch(() => {});\n",
    "statement": "  reader.cancel().catch(() => {});\n",
    "named-error": "  reader.cancel().catch((_e) => {});\n",
    "bare-error": "  reader.cancel().catch(_ => { });\n",
    "chain-over-lines": "  await reader\n    .cancel('why; not')\n    .finally(done)\n    .catch(() => {});\n",
    "optional-chain": "  await reader?.cancel?.().catch(() => {});\n",
    "not-null": "  reader!.cancel()!.catch(() => {});\n",
    "index": "  xs[0].cancel().catch(() => {});\n",
    "type-argument": "  await reader.cancel<string>().catch(() => {});\n",
    "called-function": "  (async () => {\n    await p;\n  })().catch(() => {});\n",
    "parentheses": "  await (p ?? reader.cancel()).catch(() => {});\n",
    "new": "  await new Job(1).run().catch(() => {});\n",
    "no-semicolons": "  const a = xs.length\n  reader.cancel(a).catch(() => {})\n  done()\n",
    "after-a-string": "  const a = 'x'\n  reader.cancel(a).catch(() => {})\n",
    "last-in-a-block": "  if (p) { reader.cancel().catch(() => {}) }\n",
    "if-without-braces": "  if (p) reader.cancel().catch(() => {});\n  else await reader.close().catch(() => {});\n",
    "after-a-comment": "  done(); // it's over\n  /* now */ reader.cancel().catch(() => {}); // ignore\n",
    "private-name": "  if (p) await this.#stop().catch(() => {});\n  await this.#ctx.#link.list(1).catch(() => {});\n",
    "void-arrow": "  const open = () => void reader.cancel().catch(() => {});\n",
    "in-an-arrow-body": "  xs.forEach((r) => {\n    r.cancel().catch(() => {});\n  });\n",
}


@pytest.mark.parametrize("name", sorted(DISCARDED))
def test_a_discarded_promise_is_a_warning_for_a_person_only(repo, name):
    n = DISCARDED[name].count(".catch(")
    assert actions(repo, DISCARDED[name]) == {"person": ["warn"] * n, "agent": ["fix"] * n}


USED = {
    "block": "  try {\n    await p;\n  } catch {}\n",
    "block-with-name": "  try {\n    await p;\n  } catch (e) {\n  }\n",
    "null": "  await reader.cancel().catch(() => null);\n",
    "undefined": "  await reader.cancel().catch(() => undefined);\n",
    "assigned": "  const a = await reader.cancel().catch(() => {});\n",
    "assigned-over-lines": "  const a =\n    await reader.cancel().catch(() => {});\n",
    "assigned-without-await": "  let a;\n  a = reader.cancel().catch(() => {});\n",
    "returned": "  return reader.cancel().catch(() => {});\n",
    "return-await": "  return await reader.cancel().catch(() => {});\n",
    "yielded": "  yield reader.cancel().catch(() => {});\n",
    "argument": "  await Promise.all([p, reader.cancel().catch(() => {})]);\n",
    "last-argument": "  done(\n    p,\n    reader.cancel().catch(() => {})\n  );\n",
    "object-value": "  done({\n    a: reader.cancel().catch(() => {}),\n  });\n",
    "private-name-assigned": "  const a = await this.#stop().catch(() => {});\n",
    "private-name-argument": "  this.#close(p.catch(() => {}));\n",
    "arrow-value": "  xs.map((r) => r.cancel().catch(() => {}));\n",
    "arrow-value-next-line": "  const f = (r: any) =>\n    r.cancel().catch(() => {});\n",
    "or": "  const a = p || reader.cancel().catch(() => {});\n",
    "conditional": "  const a = p ? reader.cancel().catch(() => {}) : 1;\n",
    "chained-on": "  await reader.cancel().catch(() => {}).then(done);\n",
    "chained-on-next-line": "  await reader.cancel().catch(() => {})\n    .then(done);\n",
    "compared": "  if (await reader.cancel().catch(() => {})) done();\n",
    "cast": "  done(p); const a = <any>reader.cancel().catch(() => {});\n",
    "template": "  const a = `x ${reader.cancel().catch(() => {})}`;\n",
    "template-over-lines": "  const a = `x\n${reader.cancel().catch(() => {})\n}`;\n",
    "for-of": "  for (const a of reader.cancel().catch(() => {})) done(a);\n",
}


@pytest.mark.parametrize("name", sorted(USED))
def test_a_used_result_and_an_empty_catch_block_stay_a_fix_for_everyone(repo, name):
    assert actions(repo, USED[name]) == {"person": ["fix"], "agent": ["fix"]}


def test_a_default_export_and_a_jsx_value_stay_a_fix(repo):
    assert actions(repo, "export default run().catch(() => {});\n", whole=True) == {"person": ["fix"], "agent": ["fix"]}
    jsx = "export const A = () => <B value={load().catch(() => {})} />;\n"
    assert actions(repo, jsx, path="src/a.tsx", whole=True) == {"person": ["fix"], "agent": ["fix"]}


def test_only_the_last_line_of_the_call_is_new(repo):
    before = "export function run(reader: any) {\n  const a = reader\n    .cancel();\n}\n"
    repo.write("src/w.ts", before)
    repo.commit("base")
    repo.write("src/w.ts", before.replace("    .cancel();", "    .cancel()\n    .catch(() => {});"))   # the start is not in the change
    repo.add()
    assert [f["action"] for f in find(repo.check("--offline"), "code.swallowed_exception")] == ["fix"]
