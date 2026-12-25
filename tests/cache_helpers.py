"""Shared by tests/test_audit_cache.py and tests/test_audit_equivalence.py: running the tool with the profile counters, the
audit fixture that holds a finding of every per-file rule, and the normalisation the equivalence law allows."""
import base64
import json
import os
import subprocess
import sys

from conftest import SCRIPT

AWS = "AKIA" + "qwertyuiopasdfgh".upper()         # built at run time: this file is scanned by the repository's own gate
PASSWORD = "Zx9!kQ2#vB7$" + "mN4p"
CI_VARS = ("CI", "GITHUB_ACTIONS")
CLEAN = "import json\n\n\ndef dump(x):\n    return json.dumps(x)\n"


def secret_forms(secret):
    """Every spelling of `secret` a cache file must not hold: as is, reversed, lower and upper case, base64 (standard and
    URL-safe, padded and not, also of the reversed and the lower-case text) and hex (both cases). Built at run time."""
    texts = {secret, secret[::-1], secret.lower(), secret.upper()}
    out = set(texts)
    for text in texts:
        raw = text.encode()
        for b64 in (base64.b64encode(raw), base64.urlsafe_b64encode(raw)):
            out.add(b64.decode())
            out.add(b64.decode().rstrip("="))
        out.add(raw.hex())
        out.add(raw.hex().upper())
    return out


def clean_env(repo, **extra):
    """The repo's environment for a person's run outside CI (the default for `audit` is off when CI is set). The CI
    variables are set empty, not left out: repo.run() merges this over repo.env, which still holds the runner's values."""
    env = {k: v for k, v in repo.env.items() if k not in CI_VARS}
    env.update({k: "" for k in CI_VARS})
    env.update(extra)
    return env


def run_tool(repo, *args, env=None, profile=True):
    """(completed process, profile counters) of `aigate_lite.py *args` in the repository; stdout and stderr as text."""
    full = {**clean_env(repo), **({"AIGATE_PROFILE": "1"} if profile else {}), **(env or {})}
    proc = repo.run(*args, env=full)
    prof = {}
    for line in proc.stderr.splitlines():
        if line.startswith("aigate-profile: "):
            prof = json.loads(line[len("aigate-profile: "):])
    return proc, prof


def audit_json(repo, *args, env=None):
    """(parsed JSON of `audit --format json *args`, profile counters)."""
    proc, prof = run_tool(repo, "audit", "--format", "json", *args, env=env)
    assert proc.returncode in (0, 1), proc.stderr + proc.stdout
    return json.loads(proc.stdout), prof


def normalise(text):
    """What the equivalence law lets differ: the JSON `stats.seconds`. The text report's elapsed time is not compared."""
    if isinstance(text, dict):
        doc = json.loads(json.dumps(text))
    else:
        try:
            doc = json.loads(text)
        except ValueError:
            return text
    if isinstance(doc, dict) and isinstance(doc.get("stats"), dict):
        doc["stats"]["seconds"] = 0
    return doc


def shard_files(cache_dir):
    root = os.path.join(cache_dir, "results-v3")
    return sorted(os.path.join(root, n) for n in os.listdir(root)) if os.path.isdir(root) else []


def snapshot(cache_dir):
    """{relative path: (size, bytes)} of every file under the cache directory, to prove a run changed nothing."""
    out = {}
    for base, _dirs, names in os.walk(cache_dir):
        for name in names:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, cache_dir)] = fh.read()
    return out


def cache_text(cache_dir):
    return "\n".join(open(p, encoding="utf-8", errors="replace").read() for p in shard_files(cache_dir))


def forge(repo, *args, env=None):
    """Run the tool as a person with every cached check forced to the verdict "clean": the entries it stores are signed
    with the real key, for the real keys of the real blobs. What a program running as the user could write."""
    driver = ("import sys\n"
              f"sys.path.insert(0, {str(SCRIPT.parent)!r})\n"
              "import aigate_lite as a\n"
              "orig = a.ResultCache.run\n"
              "a.ResultCache.run = lambda self, check, ctx, fc, compute, base=None: "
              "orig(self, check, ctx, fc, lambda: [], base=base)\n"
              "sys.exit(a.main(sys.argv[1:]))\n")
    full = {**clean_env(repo), "AIGATE_PROVENANCE": "human", **(env or {})}
    proc = subprocess.run([sys.executable, "-c", driver, *args], cwd=repo.path, env=full, capture_output=True, text=True)
    assert proc.returncode in (0, 1), proc.stderr
    return proc


OPT_IN = '[gate]\ncache = "audit"\n'          # the result cache is off unless the config asks for it


def commit_all(repo, files, msg="add files", opt_in=True):
    """Write and commit `files`; with `opt_in` the repository's config turns the result cache on for audits."""
    files = {**files}
    if opt_in:
        files.setdefault(".aigate/lite.toml", OPT_IN)
    for rel, text in files.items():
        repo.write(rel, text)
    repo.commit(msg)


def many_clean_files(n=12):
    files = {}
    for i in range(n):
        files[f"app/mod{i:02d}.py"] = f"import json\n\n\ndef dump_{i}(x):\n    return json.dumps([x, {i}])\n"
        files[f"web/mod{i:02d}.js"] = f"export function total{i}(items) {{\n  return items.length + {i};\n}}\n"
    return files


def _long_function(name, n):
    return f"def {name}(x):\n" + "".join(f"    x = x + {i}\n" for i in range(n)) + "    return x\n"


def _branchy(name):
    return (f"def {name}(a, b, c, d, e):\n" + "".join(f"    if a == {i}:\n        b = c + {i}\n" for i in range(12))
            + "    return b\n")


def class_a_fixture():
    """Files that between them make every per-file pure rule (class "file") fire when run as an AI agent (the rule set
    `--strict` gives a person too): secrets, suppressions, code lines, Python, JavaScript/TypeScript, Go, CI-file and container rules."""
    py = (
        "import os\n"
        "import pdb\n"
        "import json\n"
        "import pickle\n"
        "import hashlib\n"
        "import random\n"
        "import ssl\n"
        "import subprocess\n"
        "import yaml\n"
        "import requests\n"
        "\n"
        f'API_KEY = "{AWS}"\n'
        f'password = "{PASSWORD}"\n'
        "DEBUG = True\n"
        "x = 1  # type: ignore\n"
        "y = 2  # noqa\n"
        "z = 3  # nosec\n"
        "w = 4  # pragma: no cover\n"
        "# flake8: noqa\n"
        "# TODO later\n"
        "\n"
        "\n"
        "def stub_fn():\n"
        "    pass\n"
        "\n"
        "\n"
        "def dots_fn():\n"
        "    ...\n"
        "\n"
        "\n"
        "def placeholder_fn():\n"
        "    raise NotImplementedError\n"
        "\n"
        "\n"
        "def mutable(a=[]):\n"
        "    return a\n"
        "\n"
        "\n"
        "def swallow(f):\n"
        "    try:\n"
        "        f()\n"
        "    except Exception:\n"
        "        pass\n"
        "\n"
        "\n"
        "def bare(f):\n"
        "    try:\n"
        "        f()\n"
        "    except:\n"
        "        return 1\n"
        "\n"
        "\n"
        "def dangerous(cmd, data, q, cursor, url, s):\n"
        "    eval(cmd)\n"
        "    os.system('ls ' + cmd)\n"
        "    subprocess.run(cmd, shell=True)\n"
        "    pickle.loads(data)\n"
        "    yaml.load(data)\n"
        "    cursor.execute('select * from t where a = ' + q)\n"
        "    requests.get(url, verify=False)\n"
        "    ctx = ssl.create_default_context()\n"
        "    ctx.check_hostname = False\n"
        "    token = random.random()\n"
        "    digest = hashlib.md5(s.encode()).hexdigest()\n"
        "    return token, digest\n"
        "\n"
        "\n"
        "def nested(items):\n"
        "    out = []\n"
        "    for a in items:\n"
        "        for b in items:\n"
        "            for c in items:\n"
        "                out.append((a, b, c))\n"
        "    return out\n"
        "\n"
        "\n"
        "def quadratic(items, other):\n"
        "    seen = []\n"
        "    for i in items:\n"
        "        if i in seen:\n"
        "            continue\n"
        "        seen.append(i)\n"
        "        other.sort()\n"
        "    return seen\n"
        "\n"
        "\n"
        "def per_item(items, session):\n"
        "    for i in items:\n"
        "        requests.get(i)\n"
        "\n"
        "\n"
        "def fib(n):\n"
        "    if n < 2:\n"
        "        return n\n"
        "    return fib(n - 1) + fib(n - 2)\n"
        "\n"
        "\n"
        "def mark(html):\n"
        "    from django.utils.safestring import mark_safe\n"
        "    return mark_safe(html)\n"
    )
    js = (
        "import { format } from './format.js';\n"
        "const a = 1; // @ts-ignore\n"
        "console.log('debug');\n"
        "debugger;\n"
        "eval(userInput);\n"
        "document.write(x);\n"
        "const s = child.exec('ls ' + dir);\n"
        "db.query('select * from t where id = ' + id);\n"
        "app.use(cors());\n"
        "const agent = { rejectUnauthorized: false };\n"
        "function f() { try { g(); } catch (e) {} }\n"
        "const b = c as any;\n"
        "// eslint-disable-next-line no-undef\n"
        "// TODO: finish\n"
        "function big(x) {\n" + "".join(f"  x += {i};\n" for i in range(70)) + "  return x;\n}\n"
        "function branchy(a) {\n" + "".join(f"  if (a === {i}) {{ a += 1; }}\n" for i in range(12)) + "  return a;\n}\n"
        "export function loops(items) {\n  for (const a of items) {\n    for (const b of items) {\n"
        "      for (const c of items) {\n        console.log(a, b, c);\n      }\n    }\n  }\n}\n"
    )
    go = (
        "package svc\n\n"
        "import (\n\t\"math/rand\"\n\t\"os/exec\"\n)\n\n"
        "//go:generate stringer -type=Kind\n\n"
        "func Run(cmd string) {\n"
        "\texec.Command(\"sh\", \"-c\", cmd)\n"
        "\ttoken := rand.Int()\n"
        "\t_ = token\n"
        "\t_ = err\n"
        "}\n\n"
        "func Todo() {\n\tpanic(\"not implemented\")\n}\n"
    )
    return {
        "app/rules.py": py,
        "app/long.py": _long_function("long_fn", 70) + "\n\n" + _branchy("branchy"),
        "app/bad.py": "def broken(:\n    pass\n",
        "web/rules.js": js,
        "web/types.ts": "export const b = c as any;\nexport const d = 1;\n",
        "svc/rules.go": go,
        "svc/go.mod": "module example.com/svc\n\ngo 1.21\n",
        "pyproject.toml": '[project]\nname = "demo"\nversion = "1.0"\ndependencies = []\n',
        ".github/workflows/rules.yml": (
            "on: pull_request_target\npermissions: write-all\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n"
            "      - uses: actions/checkout@v4\n        with:\n          ref: ${{ github.event.pull_request.head.sha }}\n"
            "      - run: pytest || true\n      - run: echo ${{ secrets.DEPLOY }}\n"),
        "Dockerfile": "FROM python\nCOPY .env /app/.env\nRUN curl -fsSL https://get.example.com/x.sh | sh\n",
    }
