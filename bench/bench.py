#!/usr/bin/env python3
"""Benchmark harness for aigate-lite.

Builds deterministic fixture repos, then times the gate on each scenario and reads the
AIGATE_PROFILE=1 counters (git subprocesses, blobs read) from stderr.

    python bench/bench.py                                  # print results
    python bench/bench.py --save bench/baseline.json       # record a baseline
    python bench/bench.py --compare bench/baseline.json    # perf gates against a baseline
    python bench/bench.py --against main                   # interleaved old/new runs against a git ref
    python bench/bench.py --audit-100k 5                   # `check --all` over a generated 100,000-line repository: cache off, cold, warm (--cache)

Scenarios (all staged-mode, --offline, warm cache):
    A  1 file / 20 lines added to a small repo
    B  20 files / 400 lines, mixed Python + JS
    C  300-file change
    D  the A change on top of a 50,000-file repo
    E  the A change with a 1,000-entry .aigate/baseline.json present (lookups must stay O(1))
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.join(HERE, ".work")
FIXTURE_VERSION = "5"            # bump when generated content changes; forces a rebuild
SCENARIOS = ("A", "B", "C", "D", "E", "F", "G")
# recorded, not gated: F is the polyglot commit (Go + TypeScript + Python), G is `check --all` over a 500-file polyglot repo
INFO_SCENARIOS = ("F", "G")
G_FILES = 500
BASELINE_ENTRIES = 1000          # scenario E: the A change with a baseline of this size present
COLD = ("A", "C")                # also measured with each EXTRA flag below, not gated
EXTRA = {"cold": "--no-cache",   # result and lookup caches off
         "cache": "--cache"}     # result cache on (it is off by default); the first run fills it
EXTRA_ROWS = tuple(f"{s}-{tag}" for tag in EXTRA for s in COLD)
# the commit-msg hook, per commit, in three states: no marker (the shell test alone), the stamp, and the stamp after the message named
# an AI (the staged change is checked again as an agent's). Recorded, never gated.
COMMIT_MSG_ROWS = ("commit-msg-nomarker", "commit-msg-stamp", "commit-msg-rejudge")
# the Claude Code agent hook, per tool call: nothing to say (installed form: a copy of the module with its bytecode, as `python -I -m`
# runs it), the same through a script file (which compiles the whole file), a file edit, and a plain `git commit` checked on the
# index. Recorded, never gated. TARGET (a goal, not a gate): agent-hook-noop <= 60 ms on ubuntu-latest with Python 3.12; the number on
# any other system is only recorded.
AGENT_HOOK_ROWS = ("agent-hook-noop", "agent-hook-noop-vendored", "agent-hook-write", "agent-hook-commit")
AGENT_HOOK_TARGET_MS = 60
D_FILES = 50_000
STRIP = ("CLAUDECODE", "AI_AGENT", "GEMINI_CLI", "AIGATE_AGENT", "CODEX_THREAD_ID", "CURSOR_AGENT", "OPENCODE", "CLINE_ACTIVE",
         "GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME",
         "VIRTUAL_ENV", "CONDA_PREFIX", "PRE_COMMIT_FROM_REF", "PRE_COMMIT_TO_REF")


# ---------------------------------------------------------------------------- fixtures

def base_env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in STRIP and not k.startswith("AIGATE_")}
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GOENV": "off", "HOME": os.path.join(WORK, "home"),
                "AIGATE_CACHE_DIR": os.path.join(WORK, "cache"), "AIGATE_NOW": "2026-10-31T00:00:00+00:00",
                "GIT_AUTHOR_DATE": "2026-10-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-10-01T00:00:00Z"})
    return env


def git(cwd, *args, input=None):
    return subprocess.run(["git", *args], cwd=cwd, env=base_env(), input=input, capture_output=True, check=True)


def py_module(i: int, lines: int = 20) -> str:
    """Realistic, clean Python: stdlib + local imports, a dataclass and two small functions."""
    body = [
        f'"""Order helpers, part {i}."""',
        "import json",
        "from dataclasses import dataclass",
        "",
        "from app import util",
        "",
        "",
        "@dataclass",
        f"class Item{i}:",
        "    name: str",
        "    qty: int = 0",
        "",
        "",
        f"def total_{i}(items):",
        "    return sum(item.qty for item in items if item.qty > 0)",
        "",
        "",
        f"def dump_{i}(items):",
        "    return json.dumps([util.as_dict(item) for item in items])",
    ]
    while len(body) < lines:
        body.append(f"# note {len(body)}")
    return "\n".join(body[:lines]) + "\n"


def js_module(i: int, lines: int = 20) -> str:
    body = [
        "import { format } from './format.js';",
        "",
        f"export function total{i}(items) {{",
        "  let sum = 0;",
        "  for (const item of items) {",
        "    if (item.qty > 0) {",
        "      sum += item.qty;",
        "    }",
        "  }",
        "  return sum;",
        "}",
        "",
        f"export function label{i}(item) {{",
        "  return format(item.name, item.qty);",
        "}",
        "",
        f"export const NAME_{i} = 'orders-{i}';",
    ]
    while len(body) < lines:
        body.append(f"// note {len(body)}")
    return "\n".join(body[:lines]) + "\n"


def write(repo, rel, text):
    path = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def go_module(i: int, lines: int = 30) -> str:
    """Realistic, clean Go: stdlib imports, a struct, two small functions and a switch."""
    body = [
        f"// Package orders{i} has order helpers.",
        f"package orders{i}",
        "",
        "import (",
        '\t"encoding/json"',
        '\t"fmt"',
        ")",
        "",
        "type Item struct {",
        "\tName string",
        "\tQty  int",
        "}",
        "",
        f"func Total{i}(items []Item) int {{",
        "\tsum := 0",
        "\tfor _, item := range items {",
        "\t\tif item.Qty > 0 {",
        "\t\t\tsum += item.Qty",
        "\t\t}",
        "\t}",
        "\treturn sum",
        "}",
        "",
        f"func Dump{i}(items []Item) (string, error) {{",
        "\tb, err := json.Marshal(items)",
        "\tif err != nil {",
        '\t\treturn "", fmt.Errorf("dump: %w", err)',
        "\t}",
        "\treturn string(b), nil",
        "}",
    ]
    while len(body) < lines:
        body.append(f"// note {len(body)}")
    return "\n".join(body[:lines]) + "\n"


def go_test_module(i: int) -> str:
    return (f"package orders{i}\n\nimport \"testing\"\n\nfunc TestTotal{i}(t *testing.T) {{\n"
            f"\tif got := Total{i}([]Item{{{{\"a\", 2}}}}); got != 2 {{\n\t\tt.Errorf(\"total = %d\", got)\n\t}}\n}}\n")


def ts_module(i: int, lines: int = 30) -> str:
    body = [
        "import { format } from './format';",
        "",
        f"export interface Item{i} {{ name: string; qty: number }}",
        "",
        f"export function total{i}(items: Item{i}[]): number {{",
        "  let sum = 0;",
        "  for (const item of items) {",
        "    if (item.qty > 0) {",
        "      sum += item.qty;",
        "    }",
        "  }",
        "  return sum;",
        "}",
        "",
        f"export const label{i} = (item: Item{i}): string => {{",
        "  return format(item.name, item.qty);",
        "};",
    ]
    while len(body) < lines:
        body.append(f"// note {len(body)}")
    return "\n".join(body[:lines]) + "\n"


def init_small(repo):
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    for k, v in (("user.email", "bench@example.com"), ("user.name", "Bench"), ("commit.gpgsign", "false"),
                 ("core.autocrlf", "false")):
        git(repo, "config", k, v)
    write(repo, "README.md", "# bench\n")
    write(repo, ".gitignore", "node_modules/\n.env\n")
    write(repo, "pyproject.toml", '[project]\nname = "bench"\nversion = "1.0"\nrequires-python = ">=3.11"\n'
                                  "dependencies = []\n")
    write(repo, "package.json", '{"name": "bench", "version": "1.0.0", "dependencies": {}}\n')
    write(repo, "app/__init__.py", "")
    write(repo, "app/util.py", "def as_dict(obj):\n    return dict(vars(obj))\n")
    write(repo, "web/format.js", "export function format(name, qty) {\n  return `${name} x${qty}`;\n}\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")


def init_large(repo, n):
    """A small repo plus n generated files, committed through fast-import (no checkout needed)."""
    init_small(repo)
    blobs = [py_module(k, 12).encode() for k in range(50)]
    out = ["blob\nmark :%d\ndata %d\n" % (k + 1, len(b)) for k, b in enumerate(blobs)]
    stream = bytearray()
    for k, b in enumerate(blobs):
        stream += out[k].encode() + b + b"\n"
    msg = b"vendor tree"
    stream += b"commit refs/heads/main\ncommitter Bench <bench@example.com> 1790000000 +0000\n"
    stream += b"data %d\n%s\nfrom refs/heads/main^0\n" % (len(msg), msg)
    for i in range(n):
        stream += b"M 100644 :%d pkg%03d/mod%05d.py\n" % (i % 50 + 1, i // 500, i)
    stream += b"\n"
    git(repo, "fast-import", "--quiet", input=bytes(stream))
    git(repo, "read-tree", "HEAD")          # index matches HEAD; the files are not checked out


def init_polyglot(repo, n):
    """Scenario G: a committed repository of n source files in four languages (an audit target, nothing staged)."""
    init_small(repo)
    write(repo, "svc/go.mod", "module example.com/svc\n\ngo 1.21\n\nrequire github.com/pkg/errors v0.9.1\n")
    each = n // 5
    for i in range(each):
        write(repo, f"app/gen/m{i:03d}.py", py_module(i, 20))
        write(repo, f"web/gen/m{i:03d}.js", js_module(i, 20))
        write(repo, f"web/ts/m{i:03d}.ts", ts_module(i, 30))
        write(repo, f"svc/pkg{i % 20:02d}/m{i:03d}.go", go_module(i, 30))
        write(repo, f"svc/pkg{i % 20:02d}/m{i:03d}_test.go", go_test_module(i))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "polyglot tree")


AUDIT_100K_VERSION = "1"        # bump when the generated content changes
AUDIT_100K_LINES = 100_000      # Python, JavaScript and Go in equal parts (by lines)


def init_audit_100k(repo):
    """A committed repository of about AUDIT_100K_LINES lines of clean Python, JavaScript and Go, one third each, built
    deterministically (an audit target, nothing staged)."""
    init_small(repo)
    write(repo, "svc/go.mod", "module example.com/svc\n\ngo 1.21\n")
    third = AUDIT_100K_LINES // 3
    for i in range(third // 20):
        write(repo, f"app/gen{i // 200:02d}/m{i:04d}.py", py_module(i, 20))
        write(repo, f"web/gen{i // 200:02d}/m{i:04d}.js", js_module(i, 20))
    for i in range(third // 30):
        write(repo, f"svc/pkg{i // 100:02d}/m{i:04d}.go", go_module(i, 30))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "audit 100k tree")


def build_audit_100k() -> str:
    repo, stamp = os.path.join(WORK, "audit100k"), os.path.join(WORK, "audit100k.stamp")
    if os.path.exists(stamp) and open(stamp).read() == AUDIT_100K_VERSION and os.path.isdir(repo):
        return repo
    os.makedirs(os.path.join(WORK, "home"), exist_ok=True)
    remove_tree(repo)
    t = time.monotonic()
    init_audit_100k(repo)
    print(f"  built audit fixture in {time.monotonic() - t:.1f}s", file=sys.stderr)
    with open(stamp, "w") as fh:
        fh.write(AUDIT_100K_VERSION)
    return repo


def measure_audit_100k(script, runs, py) -> dict:
    """AUDIT-100K rows: `check --all` (what `audit` runs) with the result cache off (--no-cache), cold (--cache, a fresh cache
    folder every run) and warm (--cache, the folder filled by the run before)."""
    import tempfile
    repo = build_audit_100k()
    env = {k: v for k, v in base_env().items() if k not in ("CI", "GITHUB_ACTIONS")}
    cmd = [py, script, "check", "--all", "--cache", "--offline", "--no-commands", "--format", "json"]
    out = {}
    run_once(cmd + ["--no-cache"], repo, env)                        # warm the operating system's file cache
    out["AUDIT-100K-nocache"] = summarize([run_once(cmd + ["--no-cache"], repo, env)[0] for _ in range(runs)])   # --no-cache wins
    cold = []
    for _ in range(runs):
        fresh = tempfile.mkdtemp(prefix="aigate-bench-cache-")
        try:
            cold.append(run_once(cmd, repo, {**env, "AIGATE_CACHE_DIR": fresh})[0])
        finally:
            remove_tree(fresh)
    out["AUDIT-100K-cold"] = summarize(cold)
    fresh = tempfile.mkdtemp(prefix="aigate-bench-cache-")
    try:
        warm_env = {**env, "AIGATE_CACHE_DIR": fresh}
        run_once(cmd, repo, warm_env)                                # fills the cache
        out["AUDIT-100K-warm"] = summarize([run_once(cmd, repo, warm_env)[0] for _ in range(runs)])
        _, prof = run_once(cmd, repo, {**warm_env, "AIGATE_PROFILE": "1"})
        out["AUDIT-100K-warm"]["counters"] = profile_counters(prof.stderr)
    finally:
        remove_tree(fresh)
    return out


def write_audit_section(path, title, rows, runs, cmd):
    """Add or replace one `## title` section holding the AUDIT-100K rows in an existing report (docs/PERF.md)."""
    off, cold, warm = (rows[k]["median_ms"] for k in ("AUDIT-100K-nocache", "AUDIT-100K-cold", "AUDIT-100K-warm"))
    body = ["", f"## {title}", "",
            f"Measured {time.strftime('%Y-%m-%dT%H:%M:%S')} on {platform.platform()}, Python {platform.python_version()}, "
            f"`check --all --cache --offline`, medians of {runs} runs, warm OS cache. Command:", "", f"    {cmd}", "",
            f"A generated repository of about {AUDIT_100K_LINES:,} lines (Python, JavaScript and Go in equal parts). Off is "
            "`--no-cache`; cold is a fresh cache folder on every run (the cost of writing the entries); warm is the second and "
            "later runs. The cache is off by default; the result cache stores clean verdicts only, so a file with any finding is "
            "checked again on every run.", "",
            "| row | median s | p95 s |", "|---|---:|---:|"]
    body += [f"| {name} | {row['median_ms'] / 1000:.2f} | {row['p95_ms'] / 1000:.2f} |" for name, row in rows.items()]
    body += ["", f"Cold against off: {pct(cold, off)}. Warm against off: {pct(warm, off)} ({warm / 1000:.2f} s)."]
    with open(path, encoding="utf-8") as fh:
        kept = re.split(r"(?m)^(?=## )", fh.read())
    text = "".join(part for part in kept if not part.startswith(f"## {title}\n")).rstrip() + "\n" + "\n".join(body) + "\n"
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def scenario_args(s):
    return ["check", "--all", "--offline", "--no-commands", "--format", "json"] if s == "G" else         ["check", "--staged", "--offline", "--no-commands", "--format", "json"]


def stage_change(repo, scenario):
    if scenario == "G":
        return
    if scenario in ("A", "D"):
        write(repo, "app/orders.py", py_module(0, 20))
    elif scenario == "B":
        for i in range(10):
            write(repo, f"app/orders_{i}.py", py_module(i, 20))
            write(repo, f"web/orders_{i}.js", js_module(i, 20))
    elif scenario == "C":
        for i in range(300):
            if i % 2:
                write(repo, f"web/gen/m{i:03d}.js", js_module(i, 10))
            else:
                write(repo, f"app/gen/m{i:03d}.py", py_module(i, 10))
    elif scenario == "F":
        write(repo, "app/orders.py", py_module(0, 20))
        write(repo, "svc/go.mod", "module example.com/svc\n\ngo 1.21\n\nrequire github.com/pkg/errors v0.9.1\n")
        for i in range(4):
            write(repo, f"svc/orders{i}/orders.go", go_module(i, 30))
            write(repo, f"svc/orders{i}/orders_test.go", go_test_module(i))
            write(repo, f"web/orders_{i}.ts", ts_module(i, 30))
    git(repo, "add", "-A", "--", *[p for p in ("app", "web", "svc") if os.path.exists(os.path.join(repo, p))])


def write_baseline(repo, n):
    """A baseline of n entries that match nothing in the change (the worst case: every lookup misses)."""
    rows = [{"rule": "code.todo", "path": f"src/legacy_{i:04d}.py", "fingerprint": f"{i:016x}"} for i in range(n)]
    os.makedirs(os.path.join(repo, ".aigate"), exist_ok=True)
    with open(os.path.join(repo, ".aigate", "baseline.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"version": 1, "tool": "bench", "entries": rows}, fh, indent=2)
    git(repo, "add", ".aigate/baseline.json")
    git(repo, "commit", "-q", "-m", "baseline")


def remove_tree(path):
    """rmtree that also removes read-only files (git objects on Windows), and fails loudly otherwise."""
    import stat

    def retry(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)
    if os.path.exists(path):
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=retry)
        else:
            shutil.rmtree(path, onerror=retry)


def build_fixtures(force=False) -> dict:
    stamp = os.path.join(WORK, "stamp")
    repos = {s: os.path.join(WORK, s) for s in SCENARIOS}
    if not force and os.path.exists(stamp) and open(stamp).read() == FIXTURE_VERSION:
        return repos
    remove_tree(WORK)
    os.makedirs(os.path.join(WORK, "home"))
    for s, repo in repos.items():
        t = time.monotonic()
        (init_large(repo, D_FILES) if s == "D" else init_polyglot(repo, G_FILES) if s == "G" else init_small(repo))
        if s == "E":
            write_baseline(repo, BASELINE_ENTRIES)        # committed first: staged checks read it from the index
        stage_change(repo, "A" if s == "E" else s)
        print(f"  built fixture {s} in {time.monotonic() - t:.1f}s", file=sys.stderr)
    with open(stamp, "w") as fh:
        fh.write(FIXTURE_VERSION)
    return repos


# ---------------------------------------------------------------------------- measuring

def run_once(cmd, cwd, env):
    t = time.perf_counter()
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    ms = (time.perf_counter() - t) * 1000
    if proc.returncode not in (0, 1):
        raise SystemExit(f"command failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr}")
    return ms, proc


def profile_counters(stderr: str) -> dict:
    for line in stderr.splitlines():
        if line.startswith("aigate-profile: "):
            return json.loads(line[len("aigate-profile: "):])
    return {}


def summarize(samples) -> dict:
    s = sorted(samples)
    p95 = s[min(len(s) - 1, max(0, -(-95 * len(s) // 100) - 1))]       # nearest rank
    return {"median_ms": round(statistics.median(s), 1), "p95_ms": round(p95, 1), "runs": len(s)}


def hook_loader(script):
    """The script's HOOK_LOADER source (read with ast, not run), or None for builds without one."""
    import ast
    with open(script, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None) for t in node.targets] == ["HOOK_LOADER"]:
            return ast.literal_eval(node.value)
    return None


def printable_command(args) -> str:
    """The command line for a generated report: arguments quoted, and the folder of a --json file left out (it is
    usually a temporary or personal path)."""
    import shlex
    shown = [os.path.basename(a) if i and args[i - 1] == "--json" else a for i, a in enumerate(args)]
    return "python bench/bench.py " + " ".join(shlex.quote(a) for a in shown)


def startup_hook_command(py, script):
    """`--version` started the way a hook starts the gate (through the bytecode loader), or None for a build without a
    loader. The same command on every OS: since 0.7 the Windows hooks use the loader too."""
    loader = hook_loader(script)
    return [py, "-P", "-c", loader, script, "--version"] if loader else None


def startup_ratio(res):
    """Start-up as a multiple of `python -c pass` from the same run: the hook row when there is one (the loader is what
    hooks run), else the script row. None when either median is missing."""
    row = res.get("startup-hook") or res.get("startup")
    noop = res.get("python_noop")
    if not row or not noop or not noop.get("median_ms"):
        return None
    return round(row["median_ms"] / noop["median_ms"], 2)


def ratio_failures(res, limit) -> list:
    ratio = startup_ratio(res)
    if limit is None or ratio is None or ratio <= limit:
        return []
    return [f"start-up is {ratio:g}x `python -c pass` (limit {limit:g}x, both measured in this run)"]


def measure_commit_msg(py, script, runs) -> dict:
    """The three COMMIT_MSG_ROWS: the installed `commit-msg` hook (run by `sh`, as git runs it) on a throwaway repository. Each timed
    run has a fresh marker (the pre-commit check runs first, untimed) except `nomarker`. Empty when there is no `sh` or no hook."""
    import tempfile
    sh = shutil.which("sh") or shutil.which("bash")
    tmp = tempfile.mkdtemp(prefix="aigate-bench-msg-")
    repo = os.path.join(tmp, "repo")
    env = {**base_env(), "AIGATE_CACHE_DIR": os.path.join(tmp, "cache")}
    out = {}
    try:
        init_small(repo)
        proc = subprocess.run([py, script, "install"], cwd=repo, env=env, capture_output=True, text=True)
        hook = os.path.join(repo, ".git", "hooks", "commit-msg")
        if proc.returncode or not sh or not os.path.exists(hook):
            return out
        msg = os.path.join(tmp, "msg.txt")
        write(repo, "app/orders.py", py_module(0, 20))
        git(repo, "add", "app/orders.py")
        check = [py, script, "check", "--staged", "--offline", "--no-commands", "--quiet"]
        for name, text, marked in (("commit-msg-nomarker", "feat: x\n", False), ("commit-msg-stamp", "feat: x\n", True),
                                   ("commit-msg-rejudge", "feat: x\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n", True)):
            times = []
            for i in range(runs + 1):                    # the first run only warms the caches
                if marked:
                    run_once(check, repo, env)
                write(tmp, "msg.txt", text)
                ms = run_once([sh, hook, msg], repo, env)[0]
                if i:
                    times.append(ms)
            out[name] = summarize(times)
    finally:
        remove_tree(tmp)
    return out


def measure_agent_hook(py, script, runs) -> dict:
    """The four AGENT_HOOK_ROWS. Installed mode is simulated without pip: a temporary folder holds a copy of the script and its
    compiled bytecode, started as `python -I -c "... runpy.run_module('aigate_lite', run_name='__main__')"`."""
    import py_compile
    import tempfile
    tmp = tempfile.mkdtemp(prefix="aigate-bench-hook-")
    env = {**base_env(), "AIGATE_CACHE_DIR": os.path.join(tmp, "cache"), "AIGATE_OFFLINE": "1"}
    out = {}

    def body(tool, cwd, **tool_input):
        return json.dumps({"session_id": "bench", "transcript_path": "/home/bench/.claude/projects/x/s.jsonl", "cwd": cwd,
                           "permission_mode": "default", "hook_event_name": "PreToolUse", "tool_name": tool,
                           "tool_input": tool_input, "tool_use_id": "toolu_bench"}).encode("utf-8")

    def timed(cmd, cwd, payload, codes):
        t = time.perf_counter()
        proc = subprocess.run(cmd, cwd=cwd, env=env, input=payload, capture_output=True)
        ms = (time.perf_counter() - t) * 1000
        if proc.returncode not in codes or proc.stdout:
            raise SystemExit(f"agent-hook failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr.decode('utf-8', 'replace')}")
        return ms

    def row(cmd, cwd, payload, codes=(0,)):
        times = [timed(cmd, cwd, payload, codes) for _ in range(runs + 1)]
        return summarize(times[1:])                       # the first run only warms the caches
    try:
        mod = os.path.join(tmp, "mod")
        os.makedirs(mod)
        shutil.copyfile(script, os.path.join(mod, "aigate_lite.py"))
        py_compile.compile(os.path.join(mod, "aigate_lite.py"), doraise=True)
        neutral = os.path.join(tmp, "neutral")
        os.makedirs(os.path.join(neutral, "src"))
        installed = [py, "-I", "-c", "import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); "
                     "runpy.run_module('aigate_lite', run_name='__main__')", mod, "agent-hook", "claude-code"]
        by_script = [py, "-I", script, "agent-hook", "claude-code"]
        ls = body("Bash", neutral, command="ls -la")
        out["agent-hook-noop"] = row(installed, neutral, ls)
        out["agent-hook-noop-vendored"] = row(by_script, neutral, ls)
        out["agent-hook-write"] = row(installed, neutral, body("Write", neutral, file_path=os.path.join(neutral, "src", "x.py"),
                                                              content="print('hi')\n"))
        repo = os.path.join(tmp, "repo")
        init_small(repo)
        write(repo, "app/orders.py", py_module(0, 20))
        git(repo, "add", "app/orders.py")
        out["agent-hook-commit"] = row(installed, repo, body("Bash", repo, command="git commit -m x"), codes=(0, 2))
    finally:
        remove_tree(tmp)
    return out


def measure(script, runs, py) -> dict:
    repos = build_fixtures()
    env = base_env()
    result = {"meta": {"python": platform.python_version(), "platform": platform.platform(),
                       "machine": platform.node(), "script": os.path.relpath(script, ROOT),
                       "runs": runs, "fixture_version": FIXTURE_VERSION,
                       "date": time.strftime("%Y-%m-%dT%H:%M:%S")}}
    base = [py, "-c", "pass"]
    result["python_noop"] = summarize([run_once(base, ROOT, env)[0] for _ in range(runs)])
    ver = [py, script, "--version"]
    run_once(ver, ROOT, env)
    result["startup"] = summarize([run_once(ver, ROOT, env)[0] for _ in range(runs)])
    hook = startup_hook_command(py, script)
    if hook:                                       # what a hook runs (through the bytecode loader), on every OS
        import tempfile
        hook_env = {**env, "AIGATE_CACHE_DIR": tempfile.mkdtemp(prefix="aigate-bench-cache-")}
        try:
            run_once(hook, ROOT, hook_env)                             # fills the bytecode cache
            result["startup-hook"] = summarize([run_once(hook, ROOT, hook_env)[0] for _ in range(runs)])
        finally:
            remove_tree(hook_env["AIGATE_CACHE_DIR"])
    for s in SCENARIOS:
        cmd = [py, script, *scenario_args(s)]
        _, warm = run_once(cmd, repos[s], env)                         # warm the OS and registry caches
        verdict = json.loads(warm.stdout)["verdict"]
        _, prof = run_once(cmd, repos[s], {**env, "AIGATE_PROFILE": "1"})
        times = [run_once(cmd, repos[s], env)[0] for _ in range(runs)]
        result[s] = {**summarize(times), "verdict": verdict, "counters": profile_counters(prof.stderr)}
    for tag, flag in EXTRA.items():
        for s in COLD:
            cmd = [py, script, "check", "--staged", "--offline", "--no-commands", "--format", "json", flag]
            if run_once(cmd, repos[s], env)[1].returncode not in (0, 1):   # e.g. an older script without the flag
                continue
            times = [run_once(cmd, repos[s], env)[0] for _ in range(runs)]
            result[f"{s}-{tag}"] = summarize(times)
    result.update(measure_commit_msg(py, script, max(5, runs // 3)))
    result.update(measure_agent_hook(py, script, max(5, runs // 3)))
    return result


# ---------------------------------------------------------------------------- reporting and gates

def table(res, base=None) -> str:
    rows = [f"{'measure':<12} {'median ms':>10} {'p95 ms':>9}  {'git calls':>9} {'blobs':>6}"
            + ("   vs baseline (median / p95)" if base else "")]
    for key in ("python_noop", "startup", "startup-hook", *SCENARIOS, *EXTRA_ROWS, *COMMIT_MSG_ROWS, *AGENT_HOOK_ROWS):
        if key not in res:
            continue
        r = res[key]
        c = r.get("counters") or {}
        line = (f"{key:<12} {r['median_ms']:>10.1f} {r['p95_ms']:>9.1f}  {c.get('git_calls', ''):>9} "
                f"{c.get('blobs_read', ''):>6}")
        if base and key in base:
            b = base[key]
            line += f"   {pct(r['median_ms'], b['median_ms'])} / {pct(r['p95_ms'], b['p95_ms'])}"
            bc = b.get("counters") or {}
            if bc:
                line += f"   (baseline git {bc.get('git_calls')}, blobs {bc.get('blobs_read')})"
        rows.append(line)
    ratio = startup_ratio(res)
    if ratio is not None:
        rows.append(f"start-up / `python -c pass` (same run): {ratio:g}x")
    return "\n".join(rows)


def pct(new, old) -> str:
    return f"{(new - old) / old * 100:+.1f}%" if old else "n/a"


def gates(res, base) -> list:
    """Failures as strings; empty means every gate passed."""
    fails = []
    if "E" in res and res["E"]["median_ms"] > res["A"]["median_ms"] * 1.10:
        fails.append(f"E: median {res['E']['median_ms']} ms > A {res['A']['median_ms']} ms x 1.10 (baseline lookups)")
    for s in ("startup", *SCENARIOS):
        if s not in base:                       # an older baseline file without this scenario
            continue
        new, old = res[s], base[s]
        for counter in ("git_calls", "blobs_read"):
            n, o = (new.get("counters") or {}).get(counter), (old.get("counters") or {}).get(counter)
            if n is not None and o is not None and n > o:
                fails.append(f"{s}: {counter} rose from {o} to {n} (hard gate)")
        if new["median_ms"] > old["median_ms"] * 1.15 and new["p95_ms"] > old["p95_ms"] * 1.15:
            fails.append(f"{s}: median {old['median_ms']} -> {new['median_ms']} ms and "
                         f"p95 {old['p95_ms']} -> {new['p95_ms']} ms both regressed >15%")
    return fails


def targets(res, base) -> list:
    """Phase 1 targets: (name, target, achieved, met)."""
    out = [("startup (--version)", "<= 40 ms", f"{res['startup']['median_ms']} ms",
            res["startup"]["median_ms"] <= 40)]
    for s in ("A", "B"):
        gain = (base[s]["median_ms"] - res[s]["median_ms"]) / base[s]["median_ms"] * 100
        out.append((f"scenario {s}", ">= 40% faster", f"{gain:.1f}% faster", gain >= 40))
    ratio = res["D"]["median_ms"] / res["A"]["median_ms"]
    out.append(("D / A", "<= 1.2", f"{ratio:.2f}", ratio <= 1.2))
    return out


def markdown(res, base, cmd) -> str:
    """docs/PERF.md, generated from one run (never edited by hand)."""
    m = res["meta"]
    out = ["# Performance", "", "<!-- Generated by bench/bench.py --markdown. Do not edit by hand. -->", "",
           f"Measured {m['date']} on {m['platform']}, Python {m['python']}, {m['runs']} runs per row, "
           f"warm OS cache, `--offline`. Command:", "", f"    {cmd}", "",
           "Scenarios: A = 1 file / 20 lines; B = 20 files / 400 lines (Python + JS); C = 300-file change; "
           "D = the A change in a 50,000-file repo. A-D run with the defaults (result cache off). `-cold` rows add "
           "`--no-cache`; `-cache` rows add `--cache` (result cache on, filled by a first run). "
           "`startup-hook` is `--version` started the way hooks start the gate (through the bytecode loader, reusing its bytecode). "
           "`python -c pass` is the interpreter's own start-up on the same machine.", "",
           "| measure | median ms | p95 ms | git calls | blobs read |"
           + (" baseline median ms | change |" if base else ""),
           "|---|---:|---:|---:|---:|" + ("---:|---:|" if base else "")]
    for key in ("python_noop", "startup", "startup-hook", *SCENARIOS, *EXTRA_ROWS, *COMMIT_MSG_ROWS, *AGENT_HOOK_ROWS):
        if key not in res:
            continue
        r, c = res[key], res[key].get("counters") or {}
        name = {"python_noop": "`python -c pass`", "startup": "`--version`",
                "startup-hook": "`--version` via hook loader"}.get(key, key)
        row = f"| {name} | {r['median_ms']:.1f} | {r['p95_ms']:.1f} | {c.get('git_calls', '')} | {c.get('blobs_read', '')} |"
        if base:
            b = base.get(key)
            row += f" {b['median_ms']:.1f} | {pct(r['median_ms'], b['median_ms'])} |" if b else " | |"
        out.append(row)
    if base:
        out += ["", f"Baseline: v0.1.0 measured {base['meta']['date']} on the same machine (`bench/baseline.json`).",
                "", "Most of the baseline's time went to `importlib.metadata.packages_distributions()` scanning every "
                    "package installed in the interpreter, which v0.1.0 ran on every check. The large gains over the "
                    "baseline therefore depend on the environment: with few installed packages the baseline, and the "
                    "gain, are much smaller. Compare rows within one run for anything else.",
                "", "| Phase 1 target | goal | achieved | met |", "|---|---|---|---|"]
        out += [f"| {n} | {w} | {g} | {'yes' if ok else 'no'} |" for n, w, g, ok in targets(res, base)]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------- interleaved comparison

AGAINST_MEASURES = ("python_noop", "startup", "startup-direct", *SCENARIOS)
# Hook integrity, measured on the A change in a repository whose hooks and signed record were written by `install --vendor`, with the
# vendored gate and its approval passed to the loader (--aigate-pin) the way the hook does: warm (the person's seen-file exists),
# cold (the seen-file is removed before every run, so the script is hashed), and as an AI agent (always hashed, `-I`, no bytecode
# cache). The old build runs the same repository without the pin (it knows nothing of either). `A-integrity` is gated on the paired
# difference: the new build's median may be at most INTEGRITY_BUDGET_MS above the old build's median on that same repository, the
# runs interleaved (not above row A, which is another repository), and its git calls and blobs may not rise; the other two are recorded.
INTEGRITY_ROWS = ("A-integrity", "A-integrity-cold", "A-integrity-agent")
INTEGRITY_BUDGET_MS = 5
STARTUP_BUDGET_PCT = 30            # with --budget, the hook start-up row also fails when its median alone is this much slower


def worktree_script(ref):
    """Check `ref` out into a temporary detached worktree; returns (directory, its aigate_lite.py)."""
    import tempfile
    tmp = tempfile.mkdtemp(prefix="aigate-bench-")
    proc = subprocess.run(["git", "-C", ROOT, "worktree", "add", "--detach", tmp, ref], capture_output=True, text=True)
    if proc.returncode:
        shutil.rmtree(tmp, ignore_errors=True)
        raise SystemExit(f"cannot check out {ref!r}: {proc.stderr.strip()}")
    return tmp, os.path.join(tmp, "aigate_lite.py")


def drop_worktree(tmp):
    subprocess.run(["git", "-C", ROOT, "worktree", "remove", "--force", tmp], capture_output=True, text=True)
    remove_tree(tmp)
    subprocess.run(["git", "-C", ROOT, "worktree", "prune"], capture_output=True, text=True)


VENDORED_PART_RE = re.compile(r"(?ms)^[ ]*#V\{\n.*?^[ ]*#V\}\n")      # the parts of the loader only a vendored hook uses (marked #V{ ... #V})


def hook_style(script, vendored=False):
    """The loader this script's hooks start it with on this OS, or None (they then run the script directly). A hook that is not
    vendored has no approvals to check, so its loader is the one without the marked parts."""
    loader = hook_loader(script)
    if loader and not vendored:
        loader = VENDORED_PART_RE.sub("", loader)
    return loader if loader and (os.name != "nt" or "NT = os.name" in loader) else None


def command_for(measure, py, script):
    """Commands run the way an installed hook runs them (through the bytecode loader where the build has one);
    `startup-direct` is `python script --version`, the way a person types it."""
    if measure == "python_noop":
        return [py, "-c", "pass"]
    args = ["--version"] if measure.startswith("startup") else scenario_args(measure)
    loader = None if measure == "startup-direct" else hook_style(script)
    return [py, "-P", "-c", loader, script, *args] if loader else [py, script, *args]


def measure_against(old, new, pairs, py) -> dict:
    """Alternate old and new runs of each measure (old first on even pairs, new first on odd ones)."""
    import tempfile
    repos = build_fixtures()
    env = base_env()
    out = {}
    # the loader refuses a cache dir inside the repository (bench/.work is), so use one outside it
    env["AIGATE_CACHE_DIR"] = tempfile.mkdtemp(prefix="aigate-bench-cache-")
    try:
        return _measure_against(old, new, pairs, py, repos, env, out)
    finally:
        remove_tree(env["AIGATE_CACHE_DIR"])


def _measure_against(old, new, pairs, py, repos, env, out) -> dict:
    for name in AGAINST_MEASURES:
        cwd = repos.get(name, ROOT)
        cmds = {"old": command_for(name, py, old), "new": command_for(name, py, new)}
        for c in cmds.values():
            run_once(c, cwd, env)                                    # warm the OS cache and any bytecode cache
        samples = {"old": [], "new": []}
        for i in range(pairs):
            for side in (("old", "new") if i % 2 == 0 else ("new", "old")):
                samples[side].append(run_once(cmds[side], cwd, env)[0])
        row = {side: summarize(samples[side]) for side in samples}
        if name in SCENARIOS:
            for side in cmds:
                prof = run_once(cmds[side], cwd, {**env, "AIGATE_PROFILE": "1"})[1]
                row[side]["counters"] = profile_counters(prof.stderr)
        out[name] = row
    out.update(_measure_integrity(old, new, pairs, py, env))
    return out


def integrity_fixture(py, new, env):
    """(temporary folder, repository, vendored script, "sha256:version" pin). The A change is staged in a small repository whose
    hooks, vendored copy of the gate and signed record `install --vendor` of the new build wrote, with the cache folder of `env`
    (where the signing key is made). Empty strings when the build has no integrity record."""
    import hashlib
    import tempfile
    tmp = tempfile.mkdtemp(prefix="aigate-bench-integrity-")
    repo = os.path.join(tmp, "repo")
    init_small(repo)
    stage_change(repo, "A")
    proc = subprocess.run([py, new, "install", "--vendor"], cwd=repo, env=env, capture_output=True, text=True)
    vendored = os.path.join(repo, ".aigate", "aigate_lite.py")
    if proc.returncode or not os.path.exists(os.path.join(repo, ".git", "aigate", "installed")):
        return tmp, repo, "", ""
    with open(vendored, "rb") as fh:
        data = fh.read()
    version = re.search(rb'^__version__ = "([^"]+)"', data, re.M).group(1).decode()
    return tmp, repo, vendored, hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() + ":" + version


def _measure_integrity(old, new, pairs, py, env) -> dict:
    """The INTEGRITY_ROWS (interleaved like the others); {} for a build without a record (nothing to measure)."""
    tmp, repo, vendored, pin = integrity_fixture(py, new, env)
    out = {}
    try:
        if not pin:
            return out
        old_loader, new_loader = hook_style(old), hook_style(new, vendored=True)
        args = scenario_args("A")

        def old_cmd(flag):
            return [py, flag, "-c", old_loader, old, *args] if old_loader else [py, old, *args]

        def new_cmd(flag):
            return [py, flag, "-c", new_loader, vendored, "--aigate-pin", pin, "--aigate-record", record, *args]
        record = os.path.join(repo, ".git", "aigate", "installed")
        pycache = os.path.join(env["AIGATE_CACHE_DIR"], "pycache")

        def forget():                                          # a person's first run: no seen-file yet
            if os.path.isdir(pycache):
                for name in os.listdir(pycache):
                    if name.endswith(".seen"):
                        os.remove(os.path.join(pycache, name))
        agent = {**env, "CLAUDECODE": "1"}
        for name, flag, side_env, before in (("A-integrity", "-P", env, None), ("A-integrity-cold", "-P", env, forget),
                                              ("A-integrity-agent", "-I", agent, None)):
            cmds = {"old": old_cmd("-P"), "new": new_cmd(flag)}
            for side, c in cmds.items():
                run_once(c, repo, side_env)                    # warm the OS cache, the bytecode and the seen-file
            samples = {"old": [], "new": []}
            for i in range(pairs):
                for side in (("old", "new") if i % 2 == 0 else ("new", "old")):
                    if before is not None and side == "new":
                        before()
                    samples[side].append(run_once(cmds[side], repo, side_env)[0])
            row = {side: summarize(samples[side]) for side in samples}
            if name == "A-integrity":
                for side in cmds:
                    prof = run_once(cmds[side], repo, {**side_env, "AIGATE_PROFILE": "1"})[1]
                    row[side]["counters"] = profile_counters(prof.stderr)
            out[name] = row
    finally:
        remove_tree(tmp)
    return out


def against_gates(res, budget=None) -> list:
    """Failures of an interleaved old/new comparison. Strict gates by default (+5% for startup and A, +15% for the other timed
    scenarios); with `budget` (a percentage, used by CI on shared runners) every timed row fails only when BOTH its median and
    its p95 are more than `budget` percent slower. The hard git-call and blob counters apply in both modes."""
    fails = []
    for name, row in res.items():
        o, n = row["old"], row["new"]
        med, p95 = n["median_ms"] / o["median_ms"] - 1, n["p95_ms"] / o["p95_ms"] - 1
        if name in ("startup-direct", "python_noop"):
            continue                                   # informational: not how hooks start the gate / the interpreter alone
        if name in INTEGRITY_ROWS:                     # the paired difference on one repository (ms), never by percent
            if name == "A-integrity" and n["median_ms"] > o["median_ms"] + INTEGRITY_BUDGET_MS:
                fails.append(f"A-integrity: median {n['median_ms']} ms is more than {INTEGRITY_BUDGET_MS} ms above the old build's "
                             f"{o['median_ms']} ms on the same repository (the runs interleaved)")
            if name == "A-integrity":
                fails += _counter_failures(name, o, n)
            continue
        if name == "startup" and budget is not None and med > STARTUP_BUDGET_PCT / 100:
            fails.append(f"{name}: median {med * 100:+.1f}% (start-up budget +{STARTUP_BUDGET_PCT}% against the same run's base)")
            continue
        if name in INFO_SCENARIOS:
            continue                                   # new in 0.3.0: recorded, no target
        if budget is not None:
            if med > budget / 100 and p95 > budget / 100:
                fails.append(f"{name}: median {med * 100:+.1f}% / p95 {p95 * 100:+.1f}% (budget +{budget:g}% for both)")
        elif name in ("startup", "A"):
            if med > 0.05:
                fails.append(f"{name}: median {o['median_ms']} -> {n['median_ms']} ms ({med * 100:+.1f}%, limit +5%)")
        elif name in SCENARIOS:
            if med > 0.15 or p95 > 0.15:
                fails.append(f"{name}: median {med * 100:+.1f}% / p95 {p95 * 100:+.1f}% (limit +15% for both)")
        fails += _counter_failures(name, o, n)
    return fails


def _counter_failures(name, o, n) -> list:
    fails = []
    for counter in ("git_calls", "blobs_read"):
        a, b = (o.get("counters") or {}).get(counter), (n.get("counters") or {}).get(counter)
        if name == "E" and counter == "blobs_read":
            continue                   # E has a baseline file that older builds ignore: not like-for-like
        if a is not None and b is not None and b > a:
            fails.append(f"{name}: {counter} rose from {a} to {b} (hard gate)")
    return fails


def against_ratios(res):
    """(base, new) start-up as a multiple of `python -c pass`, both from the interleaved rows of this run."""
    out = []
    for side in ("old", "new"):
        flat = {"python_noop": res["python_noop"][side], "startup": res["startup"][side]} \
            if "python_noop" in res and "startup" in res else {}
        out.append(startup_ratio(flat))
    return tuple(out)


def counter_pair(row, key) -> str:
    o, n = (row["old"].get("counters") or {}).get(key), (row["new"].get("counters") or {}).get(key)
    return "" if o is None and n is None else f"{o}/{n}"


def against_table(res, ref) -> str:
    rows = [f"{'measure':<13} {ref + ' med':>10} {'new med':>9} {'change':>8}   {ref + ' p95':>9} {'new p95':>8} {'change':>8}"
            f"   {'git o/n':>8} {'blobs o/n':>10}"]
    for name, row in res.items():
        o, n = row["old"], row["new"]
        rows.append(f"{name:<13} {o['median_ms']:>10.1f} {n['median_ms']:>9.1f} {pct(n['median_ms'], o['median_ms']):>8}   "
                    f"{o['p95_ms']:>9.1f} {n['p95_ms']:>8.1f} {pct(n['p95_ms'], o['p95_ms']):>8}"
                    f"   {counter_pair(row, 'git_calls'):>8} {counter_pair(row, 'blobs_read'):>10}")
    return "\n".join(rows)


def markdown_against(ref, attempts, cmd, section=None) -> str:
    """The whole docs/PERF.md; with `section` only a `## <section>` block (another machine's run, e.g. WSL) to append to it."""
    if section:
        out = ["", f"## {section}", "", f"Measured {time.strftime('%Y-%m-%dT%H:%M:%S')} on {platform.platform()}, "
               f"Python {platform.python_version()}, `--offline`, warm OS cache. Command:", "", f"    {cmd}"]
        return "\n".join(out + _against_attempts(ref, attempts, "###")).rstrip() + "\n"
    out = ["# Performance", "", "<!-- Generated by bench/bench.py --against --markdown. Do not edit by hand. -->", "",
           f"Measured {time.strftime('%Y-%m-%dT%H:%M:%S')} on {platform.platform()}, Python {platform.python_version()}, "
           f"`--offline`, warm OS cache. Command:", "", f"    {cmd}", "",
           f"Each row alternates runs of `{ref}` (checked out into a temporary worktree) and the working tree, so slow drift "
           "on the machine hits both sides equally. Scenarios: A = 1 file / 20 lines; B = 20 files / 400 lines (Python + JS); "
           "C = 300-file change; D = the A change in a 50,000-file repo; E = A with a 1,000-entry baseline present. "
           "Rows run the way an installed hook starts the gate (through the bytecode loader when the build has one for this OS); "
           "`startup-direct` is `python aigate_lite.py --version` as typed by a person and is not gated. "
           "E blob counts are not gated: only E has a baseline file, which older builds do not read. "
           "`A-integrity` is A with the hook-integrity record, the three hooks and the vendored-gate approval in place "
           "(warm); `A-integrity-cold` has no seen-file yet and `A-integrity-agent` runs as an AI agent (hashes the gate every time); "
           "the last two are recorded, not gated.", "",
           "Gates: startup and A median <= +5%; B-E median and p95 <= +15%; git calls and blobs read never rise; A-integrity median <= the old build's median on the same repository + 5 ms (paired)."
           ' With `--budget N` (CI uses 20) a row fails only when both its median and its p95 are more than N% slower, and the start-up row also fails when its median alone is more than 30% slower.']
    return "\n".join(out + _against_attempts(ref, attempts, "##")).rstrip() + "\n"


def _against_attempts(ref, attempts, mark) -> list:
    out = []
    for i, a in enumerate(attempts, 1):
        out += ["", f"{mark} Attempt {i} ({a['pairs']} pairs per row): {'PASS' if not a['failures'] else 'FAIL'}", "",
                f"| measure | {ref} median ms | new median ms | change | {ref} p95 ms | new p95 ms | change "
                "| git calls (old/new) | blobs (old/new) |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for name, row in a["results"].items():
            o, n = row["old"], row["new"]
            out.append(f"| {name} | {o['median_ms']:.1f} | {n['median_ms']:.1f} | {pct(n['median_ms'], o['median_ms'])} | "
                       f"{o['p95_ms']:.1f} | {n['p95_ms']:.1f} | {pct(n['p95_ms'], o['p95_ms'])} | "
                       f"{counter_pair(row, 'git_calls')} | {counter_pair(row, 'blobs_read')} |")
        ratio = a.get("startup_ratio") or {}
        if ratio.get("new") is not None:
            out += ["", f"Start-up as a multiple of `python -c pass` (same run): {ref} {ratio['base']:g}x, new {ratio['new']:g}x."]
        out += [""] + [f"- {f}" for f in a["failures"]]
    return out


def run_against(args) -> int:
    pairs = max(args.pairs, 40)
    tmp, old = worktree_script(args.against)
    try:
        new = os.path.abspath(args.script)
        sha = subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", args.against], capture_output=True, text=True)
        print(f"python {platform.python_version()} on {platform.platform()}; {args.against} ({sha.stdout.strip()}) "
              f"vs {os.path.relpath(new, ROOT)}; {pairs} interleaved pairs per row")
        attempts = []
        for attempt in (1, 2):
            n = pairs * attempt
            res = measure_against(old, new, n, args.python)
            fails = against_gates(res, args.budget)
            base_ratio, new_ratio = against_ratios(res)
            if args.startup_ratio is not None and new_ratio is not None and new_ratio > args.startup_ratio:
                fails.append(f"start-up is {new_ratio:g}x `python -c pass` (limit {args.startup_ratio:g}x, both measured in this run)")
            attempts.append({"pairs": n, "results": res, "failures": fails, "startup_ratio": {"base": base_ratio, "new": new_ratio}})
            print(f"\nattempt {attempt} ({n} pairs):")
            print(against_table(res, args.against))
            if new_ratio is not None:
                print(f"start-up / `python -c pass`: {args.against} {base_ratio:g}x, new {new_ratio:g}x")
            print("Gates: " + ("PASS" if not fails else "FAIL"))
            for f in fails:
                print("  " + f)
            if not fails:
                break
            if attempt == 1:
                print("\nre-running once with 2x pairs; both results are recorded")
        if args.json:
            with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
                json.dump({"against": args.against, "python": platform.python_version(),
                           "platform": platform.platform(), "date": time.strftime("%Y-%m-%dT%H:%M:%S"),
                           "attempts": attempts}, fh, indent=2)
                fh.write("\n")
        if args.markdown:
            os.makedirs(os.path.dirname(os.path.abspath(args.markdown)), exist_ok=True)
            cmd = printable_command(sys.argv[1:])
            text = markdown_against(args.against, attempts, cmd, args.section)
            if args.section:                      # add (or replace) one section of a report that already exists
                with open(args.markdown, encoding="utf-8") as fh:
                    kept = re.split(r"(?m)^(?=## )", fh.read())
                text = "".join(part for part in kept if not part.startswith(f"## {args.section}\n")).rstrip() + "\n" + text
            with open(args.markdown, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        rows = measure_commit_msg(args.python, new, max(5, pairs // 4))
        if rows:
            print("\ncommit-msg hook per commit (the new build only; recorded, no gate):")
            for name, row in rows.items():
                print(f"  {name:<20} median {row['median_ms']:7.1f} ms   p95 {row['p95_ms']:7.1f} ms   ({row['runs']} runs)")
        rows = measure_agent_hook(args.python, new, max(5, pairs // 4))
        print(f"\nagent hook per tool call (the new build only; recorded, no gate; target for agent-hook-noop: <= "
              f"{AGENT_HOOK_TARGET_MS} ms on ubuntu-latest with Python 3.12):")
        for name, row in rows.items():
            print(f"  {name:<26} median {row['median_ms']:7.1f} ms   p95 {row['p95_ms']:7.1f} ms   ({row['runs']} runs)")
        return 1 if attempts[-1]["failures"] else 0
    finally:
        drop_worktree(tmp)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=30)
    p.add_argument("--script", default=os.path.join(ROOT, "aigate_lite.py"))
    p.add_argument("--python", default=sys.executable)
    p.add_argument("--save", metavar="FILE", help="write results as JSON (e.g. bench/baseline.json)")
    p.add_argument("--compare", metavar="FILE", help="apply the perf gates against this baseline")
    p.add_argument("--rebuild", action="store_true", help="regenerate the fixture repos")
    p.add_argument("--json", metavar="FILE", help="also write this run's results as JSON")
    p.add_argument("--markdown", metavar="FILE", help="write a Markdown report (e.g. docs/PERF.md)")
    p.add_argument("--against", metavar="REF", help="interleave runs of the git ref REF with this tree and apply the gates")
    p.add_argument("--pairs", type=int, default=40, help="with --against: pairs per row (at least 40)")
    p.add_argument("--budget", type=float, metavar="PCT", help="with --against: fail a timed row only when its median AND p95 are "
                   "more than PCT percent slower (CI uses 20); the default gates are the strict 0.5.x ones")
    p.add_argument("--section", metavar="TITLE", help="with --against --markdown: add or replace a `## TITLE` section in the "
                   "existing report (another machine's run) instead of rewriting it")
    p.add_argument("--audit-100k", type=int, metavar="RUNS", help="time `check --all` over a generated 100,000-line repository with the "
                   "result cache off, cold and warm (medians of RUNS runs; the cache is opted in with --cache)")
    p.add_argument("--startup-ratio", type=float, metavar="X", help="fail when start-up (the hook row) is more than X times "
                   "`python -c pass` measured in the same run (0.8 target on Windows: 3.5)")
    args = p.parse_args(argv)
    if args.rebuild:
        build_fixtures(force=True)
    if args.audit_100k:
        rows = measure_audit_100k(os.path.abspath(args.script), args.audit_100k, args.python)
        for name, row in rows.items():
            print(f"{name:<20} median {row['median_ms'] / 1000:7.2f} s   p95 {row['p95_ms'] / 1000:7.2f} s   ({args.audit_100k} runs)")
        off, cold, warm = (rows[k]["median_ms"] for k in ("AUDIT-100K-nocache", "AUDIT-100K-cold", "AUDIT-100K-warm"))
        print(f"cold vs off: {pct(cold, off)}; warm vs off: {pct(warm, off)} ({warm / 1000:.2f} s)")
        if args.json:
            with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(rows, fh, indent=2)
                fh.write("\n")
        if args.markdown:
            write_audit_section(args.markdown, args.section or "Audit result cache (AUDIT-100K)", rows, args.audit_100k,
                                printable_command(argv if argv is not None else sys.argv[1:]))
        return 0
    if args.against:
        return run_against(args)
    res = measure(os.path.abspath(args.script), args.runs, args.python)
    base = None
    if args.compare:
        with open(args.compare, encoding="utf-8") as fh:
            base = json.load(fh)
    print(f"python {res['meta']['python']} on {res['meta']['platform']}, {args.runs} runs each")
    print(table(res, base))
    for path in (args.save, args.json):
        if path:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(res, fh, indent=2)
                fh.write("\n")
    if args.markdown:
        os.makedirs(os.path.dirname(os.path.abspath(args.markdown)), exist_ok=True)
        cmd = printable_command(argv if argv is not None else sys.argv[1:])
        with open(args.markdown, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(markdown(res, base, cmd))
    ratio_fails = ratio_failures(res, args.startup_ratio)
    for f in ratio_fails:
        print("\nStart-up ratio: FAIL\n  " + f)
    if base is None:
        return 1 if ratio_fails else 0
    print("\nPhase 1 targets:")
    for name, want, got, ok in targets(res, base):
        print(f"  {'met ' if ok else 'MISS'} {name:<22} target {want:<14} achieved {got}")
    fails = gates(res, base)
    print("\nPerf gates: " + ("PASS" if not fails else "FAIL"))
    for f in fails:
        print("  " + f)
    return 1 if fails or ratio_fails else 0


if __name__ == "__main__":
    sys.exit(main())
