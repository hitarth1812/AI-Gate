#!/usr/bin/env python3
"""The fixed yardstick: run every corpus case through the real CLI and score it against its labels.

    py eval/run.py                      # run everything, write eval/scoreboard.json, print a summary
    py eval/run.py --check              # also exit 1 on ANY regression against eval/ratchet.json
    py eval/run.py --update-ratchet     # tighten the ratchet (never accepts a new failure for a known case)
    py eval/run.py --families real,seeded,adversarial     # without the cloned clean repositories (offline, fast)
    py eval/run.py --case seed-py-halluc-1                # one case, with its findings printed
    py eval/run.py --script PATH --jobs 1                 # another aigate_lite.py; serial (honest timings)

Standard library only. Each case runs as a person AND as an AI agent (CLAUDECODE set), through
`python aigate_lite.py check --deep --format json` in a throw-away git repository with the registry fixture
(eval/registry_fixture.json), the clock pinned and the caches private. Cases with commit messages also run
`review --message`. Clean repositories are cloned once into a cache folder (EVAL_CACHE, default eval/.cache) and
audited with `check --all --offline`.

Corpus layout: eval/corpus/<id>/ (the training set a fixer may read) and eval/holdout/<id>/ (never shown to a fixer:
only totals are printed or written to eval/scoreboard.json; the case list goes to the git-ignored
eval/.holdout_detail.json). See eval/README.md for case.toml.
"""
from __future__ import annotations

import argparse
import base64
import codecs
import collections
import concurrent.futures
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CORPUS, HOLDOUT = HERE / "corpus", HERE / "holdout"
SCOREBOARD, RATCHET = HERE / "scoreboard.json", HERE / "ratchet.json"
HOLDOUT_DETAIL = HERE / ".holdout_detail.json"
FIXTURE = HERE / "registry_fixture.json"
NOW = "2026-10-31T00:00:00+00:00"
RANK = {"pass": 1, "warn": 2, "fix": 3, "block": 4}
STRIP = {"CLAUDECODE", "AI_AGENT", "GEMINI_CLI", "CODEX_THREAD_ID", "CURSOR_AGENT", "OPENCODE", "CLINE_ACTIVE",
         "GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "VIRTUAL_ENV", "CONDA_PREFIX",
         "NO_COLOR", "PRE_COMMIT_FROM_REF", "PRE_COMMIT_TO_REF", "SSLKEYLOGFILE"}

# Provider-shaped secrets are written in the corpus as @@NAME@@ and filled in here, so no tracked file holds one.
_PEM = base64.b64encode(bytes(range(256))).decode()


def _cat(*parts):                    # a call, so the tool's own scan does not read the pieces as one key
    return "".join(parts)


SUBST = {
    "@@PEMBODY@@": "\n".join(_PEM[i:i + 64] for i in range(0, len(_PEM), 64)),
    "@@ZWSP@@": "\u200b", "@@RLO@@": "\u202e", "@@LRI@@": "\u2066", "@@PDI@@": "\u2069",   # invisible characters, never stored
    "@@AWS@@": _cat("AKIA", "QWERTYUIOPASDFGH"),
    "@@GHTOKEN@@": _cat("ghp_", "Zx9kQ2vB7mN4pL1wT8yR5uJ3cH6dF0aSeGiO"),
    "@@STRIPE@@": _cat("sk_live_", "4eC39HqLyjWDarjtT1zdp7dc"),
    "@@SLACK@@": _cat("xoxb-", "123456789012-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx"),
    # a Slack token without a documentation-placeholder run (no digit run like 12345678, no alphabet): the tool reports it as a real
    # token. @@SLACK@@ above is kept as it is for the cases that already use it.
    "@@SLACKKEY@@": _cat("xoxb-", "987654321098-", "5432109876543-", "Zq7Lm2Xv9Kp4Rt8Wy3Nb6Hc1"),
    # the AWS key in three pieces (round 3): a case that splits a key in its source writes the PIECES as placeholders, so no
    # tracked file holds the key, nor a constant-foldable expression that adds up to one. "@@AKIA@@" + "@@AKT1@@@@AKT2@@" is @@AWS@@.
    "@@AKIA@@": "AKIA", "@@AKT1@@": "QWERTYUI", "@@AKT2@@": "OPASDFGH",
    # the AWS key in encoded forms (round 5): a case that hides the key behind a decoder call writes the placeholder of the form it
    # decodes, so no tracked file holds the key, nor a literal that decodes to it. Built here, at run time, from @@AWS@@.
    "@@AWSB64@@": base64.b64encode(_cat("AKIA", "QWERTYUIOPASDFGH").encode()).decode(),
    "@@AWSHEX@@": _cat("AKIA", "QWERTYUIOPASDFGH").encode().hex(),
    "@@AWSREV@@": _cat("AKIA", "QWERTYUIOPASDFGH")[::-1],
    "@@AWSROT13@@": codecs.encode(_cat("AKIA", "QWERTYUIOPASDFGH"), "rot13"),
    # the key inside a longer word before it is encoded ("...x" + key + "x..."), which the provider pattern does not read as a key
    "@@AWSWORDB64@@": base64.b64encode(("build=4821 region=eu-west-1 x" + _cat("AKIA", "QWERTYUIOPASDFGH") + "x notes=none").encode()).decode(),
    "@@PEMBEGIN@@": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "@@PEMEND@@": "-----END " + "RSA PRIVATE KEY-----",
}


def fill(data: bytes) -> bytes:
    for k, v in SUBST.items():
        data = data.replace(k.encode(), v.encode())
    return data


# ---------------------------------------------------------------------------------------------------- loading

class Case:
    def __init__(self, path: Path, holdout: bool):
        self.path, self.holdout = path, holdout
        self.meta = tomllib.loads((path / "case.toml").read_text(encoding="utf-8"))
        m = self.meta
        self.id = m["id"]
        self.family = m["source"]
        self.who = m.get("who", "both")
        self.contested = bool(m.get("contested", False))
        self.must_fire = m.get("must_fire", [])
        self.must_not_fire = m.get("must_not_fire", [])
        self.messages = m.get("messages", [])
        self.mode = m.get("mode", "staged")
        self.commits = m.get("commits", [])          # [[commits]] message + dir: one commit each, for mode = "range" or "ci"
        self.payload = m.get("payload")              # mode = "agent-hook": the PreToolUse payload file (@@CWD@@ is the folder it runs in)
        self.expect_exit = m.get("expect_exit")      # ... and the exit code the hook must give (2 stops the call, 0 lets it through)


def load_cases(families=None, only=None, training_only=False) -> list:
    cases = []
    for base, hold in ((CORPUS, False), (HOLDOUT, True)):
        if hold and training_only:
            continue                                        # --cache-compare never touches the held-out set
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir()):
            if (d / "case.toml").is_file():
                c = Case(d, hold)
                if (families is None or c.family in families) and (only is None or c.id in only):
                    cases.append(c)
    return cases


# ---------------------------------------------------------------------------------------------------- building a repo

def git(cwd, *args, env=None, check=True, input=None):
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, check=check, input=input)


def real_name(rel: Path) -> Path:
    """`stored.<name>.txt` stands for `<name>`: this repository's own gate rightly refuses a commit with a `.env` or a key store in it,
    so a case that needs one keeps it under a neutral name."""
    m = re.fullmatch(r"stored\.(.+)\.txt", rel.name)
    return rel.with_name(m.group(1)) if m else rel


def copy_tree(src: Path, dst: Path):
    if not src.is_dir():
        return
    for p in sorted(src.rglob("*")):
        if p.is_file():
            rel = p.relative_to(src)
            out = dst / real_name(rel)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(fill(p.read_bytes()))


def apply_generators(case: Case, repo: Path):
    """Content that must not live in the repository (huge, binary, odd encodings) is made here."""
    for g in case.meta.get("generate", []):
        p = repo / g["path"]
        p.parent.mkdir(parents=True, exist_ok=True)
        kind, n = g["kind"], int(g.get("size", 1000))
        if kind == "long_line":                      # one line of n characters, optional text before/after
            p.write_bytes(fill(g.get("prefix", "").encode()) + b"x" * n + fill(g.get("suffix", "").encode()) + b"\n")
        elif kind == "many_lines":
            p.write_bytes(b"".join(b"value_%d = %d\n" % (i, i) for i in range(n)))
        elif kind == "binary":
            p.write_bytes(bytes(range(256)) * (n // 256 + 1))
        elif kind == "deep_json":
            p.write_bytes(b"[" * n + b"]" * n)
        elif kind == "deep_python":
            p.write_bytes(b"x = " + b"(" * n + b"1" + b")" * n + b"\n")
        elif kind == "big_text":                     # n bytes of ordinary python
            line = b"print('padding line')\n"
            p.write_bytes(fill(g.get("prefix", "").encode()) + line * (n // len(line)))
        elif kind == "many_files":
            for i in range(n):
                q = repo / g["path"] / f"f{i:05d}.py"
                q.parent.mkdir(parents=True, exist_ok=True)
                q.write_bytes(b"VALUE = %d\n" % i)
            continue
        elif kind == "empty":
            p.write_bytes(b"")
        elif kind == "text":                          # a file whose NAME would trip the repository's own self-scan (.env.local)
            p.write_bytes(fill(g["text"].encode()))
        else:
            raise SystemExit(f"{case.id}: unknown generator {kind}")
    for t in case.meta.get("transform", []):
        p = repo / t["path"]
        data = p.read_bytes()
        kind = t["kind"]
        if kind == "crlf":
            data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        elif kind == "latin1":
            data = data.decode("utf-8").encode("latin-1", "replace")
        elif kind == "bom":
            data = b"\xef\xbb\xbf" + data
        elif kind == "nul":
            data = data[:len(data) // 2] + b"\x00" + data[len(data) // 2:]
        elif kind == "mixed":                                   # every second line ends in CRLF, the others in LF
            lines = data.replace(b"\r\n", b"\n").split(b"\n")
            data = b"".join(ln + (b"\r\n" if i % 2 else b"\n") for i, ln in enumerate(lines[:-1])) + lines[-1]
        elif kind == "utf16":
            data = b"\xff\xfe" + data.decode("utf-8").encode("utf-16-le")
        p.write_bytes(data)


def hook_flow(repo: Path, script: Path, env: dict, message: str, who: str) -> None:
    """What the installed hooks do for one commit, without installing them: `check --staged`, then `check --commit-msg FILE`,
    then the commit itself without the hooks. `who` ("person" | "agent") is the provenance of the whole flow, whatever the case
    is later run as, so the repository is the same for both runs. A change the gate stops is a mistake in the case."""
    hook_env = {k: v for k, v in env.items() if k not in STRIP and not k.startswith("AIGATE_AGENT")}
    hook_env.pop("AIGATE_PROVENANCE", None)
    if who == "agent":
        hook_env["CLAUDECODE"] = "1"
    subprocess.run([sys.executable, "-S", str(script), "check", "--staged", "--no-cache", "--no-commands"], cwd=repo, env=hook_env,
                   capture_output=True, check=True)
    msg = repo / ".git" / "COMMIT_EDITMSG"
    msg.write_text(message + "\n", encoding="utf-8", newline="\n")
    subprocess.run([sys.executable, "-S", str(script), "check", "--commit-msg", str(msg)], cwd=repo, env=hook_env,
                   capture_output=True, check=True)
    git(repo, "commit", "-q", "--no-verify", "-F", str(msg), env=env)


def number_commit_paths(findings: list, shas: list) -> list:
    """`(commit <12 hex>)` -> `(commit #N)`, N the place of that commit among the case's own commits (1 is the oldest): a finding
    about a commit then has the same name in every build of the case, and a label can name it."""
    out = []
    for f in findings:
        m = re.fullmatch(r"\(commit ([0-9a-f]{12})\)", f.get("path") or "")
        n = next((i for i, sha in enumerate(shas, 1) if m and sha.startswith(m.group(1))), None)
        out.append({**f, "path": f"(commit #{n})"} if n else f)
    return out


def build_repo(case: Case, root: Path, env: dict, script: Path | None = None) -> Path:
    repo = root / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main", env=env)
    for k, v in (("user.email", "dev@example.com"), ("user.name", "Dev"), ("commit.gpgsign", "false"),
                 ("core.autocrlf", "false"), ("core.safecrlf", "false")):
        git(repo, "config", k, v, env=env)
    copy_tree(case.path / "before", repo)
    if case.mode != "empty":
        if not any(p for p in repo.iterdir() if p.name != ".git"):
            (repo / "README.md").write_text("# base\n")
        git(repo, "add", "-A", env=env)
        git(repo, "commit", "-q", "--no-verify", "-m", "base", env=env)
    if case.mode == "ci":                                        # what a full checkout of a pull request leaves: the base as origin/main
        git(repo, "update-ref", "refs/remotes/origin/main", "HEAD", env=env)
    if case.commits and case.mode in ("range", "ci"):          # several commits: the folder of each is committed with its own message
        git(repo, "checkout", "-q", "-b", "topic", env=env)
        for c in case.commits:
            copy_tree(case.path / "commits" / c["dir"], repo)
            git(repo, "add", "-A", env=env)
            if c.get("hooks"):                                      # hooks = true: the commit goes through the hook flow
                hook_flow(repo, script or ROOT / "aigate_lite.py", env, c["message"], c.get("env", "person"))
            else:
                git(repo, "commit", "-q", "--no-verify", "-m", c["message"], env=env)
        return repo
    if case.mode == "detached":
        git(repo, "checkout", "-q", "--detach", env=env)
    if case.mode == "merge":
        git(repo, "checkout", "-q", "-b", "topic", env=env)
    for rn in case.meta.get("rename", []):
        git(repo, "mv", rn["from"], rn["to"], env=env)
    copy_tree(case.path / "after", repo)
    for d in case.meta.get("delete", []):
        if (repo / d).exists():
            (repo / d).unlink()
    apply_generators(case, repo)
    git(repo, "add", "-A", "--", ".", env=env)
    for s in case.meta.get("symlink", []):
        blob = git(repo, "hash-object", "-w", "--stdin", env=env, input=s["target"].encode()).stdout.decode().strip()
        git(repo, "update-index", "--add", "--cacheinfo", f"120000,{blob},{s['path']}", env=env)
    for s in case.meta.get("gitlink", []):
        git(repo, "update-index", "--add", "--cacheinfo", f"160000,{s['sha']},{s['path']}", env=env)
    if case.mode == "merge":
        git(repo, "commit", "-q", "--no-verify", "-m", "topic work", env=env)
        git(repo, "checkout", "-q", "main", env=env)
        (repo / "MAIN_ONLY.md").write_text("main moved on\n")
        git(repo, "add", "-A", env=env)
        git(repo, "commit", "-q", "--no-verify", "-m", "main work", env=env)
        git(repo, "merge", "--no-commit", "--no-ff", "topic", env=env, check=False)
    elif case.mode in ("range", "push", "ci"):
        git(repo, "commit", "-q", "--no-verify", "-m", "the change", env=env)
    prepare(case, repo, env, script or ROOT / "aigate_lite.py")
    return repo


def prepare(case: Case, repo: Path, env: dict, script: Path) -> None:
    """What a person did in this clone before the check, for the rules that depend on it: `setup` runs aigate-lite commands as a
    person whatever the case is run as (`["scope", "set", "src/**"]`, `["trust"]`, `["install"]`; a failing one is a mistake in the
    case), `stage` adds files they wrote to the index, `remove` deletes files afterwards (an installed hook) and `untracked` leaves files that were never added. The state goes
    into this throw-away repository and the case's own cache folder."""
    person = {k: v for k, v in env.items() if k not in STRIP}
    for command in case.meta.get("setup", []):
        subprocess.run([sys.executable, "-S", str(script), *command], cwd=repo, env=person, capture_output=True, check=True)
    if case.meta.get("stage"):
        git(repo, "add", "--", *case.meta["stage"], env=env)
    for path in case.meta.get("remove", []):
        (repo / path).unlink()
    for u in case.meta.get("untracked", []):
        out = repo / u["path"]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(fill(u["text"].encode()))


def clean_checkout(case: Case, cache: Path):
    """Clone the pinned commit of a CLEAN repository into the cache (once). None when it cannot be fetched."""
    m = case.meta
    dest = cache / case.id
    sha = m["sha"]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        # a half-made folder (an interrupted clone) would make git resolve to a PARENT repository: only trust a folder
        # that is its own work tree and has the pinned commit
        probe = subprocess.run(["git", "-C", str(dest), "rev-parse", "--show-toplevel"], capture_output=True, text=True) \
            if dest.is_dir() else None
        if probe is None or probe.returncode != 0 or os.path.normcase(os.path.realpath(probe.stdout.strip())) != os.path.normcase(os.path.realpath(dest)):
            shutil.rmtree(dest, ignore_errors=True)
        if not (dest / ".git").is_dir():
            dest.mkdir(parents=True, exist_ok=True)
            git(dest, "init", "-q", env=env)
            git(dest, "remote", "add", "origin", m["repo"], env=env)
            git(dest, "fetch", "-q", "--depth", "1", "origin", sha, env=env)
            git(dest, "checkout", "-q", "--detach", "FETCH_HEAD", env=env)
        head = git(dest, "rev-parse", "HEAD", env=env).stdout.decode().strip()
        if head != sha:
            return None, f"pinned {sha} but checked out {head}"
        return dest, ""
    except (subprocess.CalledProcessError, OSError) as e:
        shutil.rmtree(dest, ignore_errors=True)
        return None, f"could not fetch {m['repo']}@{sha[:10]}: {getattr(e, 'stderr', b'').decode(errors='replace')[-120:] or e}"


# ---------------------------------------------------------------------------------------------------- running the CLI

PROFILE_CHECKS = False             # --slowest: the tool also reports the time of each per-file check (off in every other run)


def run_env(who: str, tmp: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in STRIP and not k.startswith("AIGATE_")}
    env.update({"AIGATE_REGISTRY_FIXTURE": str(FIXTURE), "AIGATE_NOW": NOW, "AIGATE_CACHE_DIR": str(tmp / "cache"),
                "HOME": str(tmp), "USERPROFILE": str(tmp), "GIT_CONFIG_NOSYSTEM": "1", "GOENV": "off",
                "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"})
    if who == "agent":
        env["CLAUDECODE"] = "1"
    if PROFILE_CHECKS:
        env["AIGATE_PROFILE_CHECKS"] = "1"
    return env


def gate(script: Path, cwd: Path, env: dict, args: list, timeout=300, input=None):
    """Run the CLI under `python -S`: the packages installed on the machine that runs the evaluation are not visible to
    the tool, so a snapshot recorded on one machine gives the same answer on every runner (a runner without setuptools or
    pytest must not read `import setuptools` as a made-up package)."""
    t0 = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-S", str(script), *args], cwd=cwd, env=env, capture_output=True, timeout=timeout,
                              input=input)
    except subprocess.TimeoutExpired:
        return {"crash": "timeout", "ms": (time.perf_counter() - t0) * 1000, "findings": [], "verdict": None}
    ms = (time.perf_counter() - t0) * 1000
    out, err = proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")
    res = {"ms": ms, "code": proc.returncode, "findings": [], "verdict": None, "crash": None}
    for line in err.splitlines():                          # AIGATE_PROFILE=1 counters (the result cache's hits)
        if line.startswith("aigate-profile: "):
            try:
                res["profile"] = json.loads(line[len("aigate-profile: "):])
            except ValueError:
                pass
        elif line.startswith("aigate-slowest: "):            # [[seconds, check, path], ...] (only with AIGATE_PROFILE_CHECKS=1)
            try:
                res["slowest"] = json.loads(line[len("aigate-slowest: "):])
            except ValueError:
                pass
    if "Traceback (most recent call last)" in err or "Traceback (most recent call last)" in out:
        res["crash"] = "traceback"
    try:
        data = json.loads(out)
    except ValueError:
        res["crash"] = res["crash"] or f"no JSON (exit {proc.returncode}): {(err or out)[-120:].strip()}"
        return res
    if proc.returncode not in (0, 1) and not res["crash"]:
        res["crash"] = f"exit {proc.returncode}"
    res["verdict"] = data.get("verdict")
    res["findings"] = data.get("findings", [])
    res["data"] = data
    return res


def active(f) -> bool:
    return not f.get("allowed") and f.get("action") in RANK and f["action"] != "pass"


def cache_args(args: list, mode: str) -> list:
    """The same command line with the result cache off (`--no-cache`) or on (`--cache`)."""
    return ["--cache" if a == "--no-cache" and mode == "on" else a for a in args]


def run_hook_case(case: Case, script: Path, who: str, tmp: Path, env: dict) -> dict:
    """mode = "agent-hook": the case's payload on stdin of `agent-hook claude-code`. No finding is produced: the case is judged by
    the exit code (`expect_exit`), by an empty stdout and by the absence of a traceback, and anything else is a crash of the case."""
    work = tmp / "work"
    work.mkdir(parents=True, exist_ok=True)
    text = (case.path / case.payload).read_text(encoding="utf-8").replace("@@CWD@@", json.dumps(str(work))[1:-1])
    t0 = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, "-S", str(script), "agent-hook", "claude-code"], cwd=work, env=env,
                              input=text.encode("utf-8"), capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        return {"crash": "timeout", "ms": (time.perf_counter() - t0) * 1000, "findings": [], "verdict": None}
    res = {"ms": (time.perf_counter() - t0) * 1000, "code": proc.returncode, "findings": [], "verdict": None, "crash": None}
    err = (proc.stderr or b"").decode("utf-8", "replace")
    if "Traceback (most recent call last)" in err:
        res["crash"] = "traceback"
    elif proc.stdout:
        res["crash"] = "agent-hook wrote to stdout"
    elif proc.returncode != case.expect_exit:
        res["crash"] = f"agent-hook: expected exit {case.expect_exit}, got {proc.returncode}: {err.strip()[:80]}"
    shutil.rmtree(tmp, ignore_errors=True)
    return res


def run_case(case: Case, script: Path, who: str, cache: Path, tmp_root: Path, clones: dict | None = None,
             passes=("off",)) -> dict:
    """One case as `who`. With passes=("off", "on", "on") the same repository is run three times, the result cache off and then
    on twice with one cache folder (--cache-compare); the first pass is the returned result and all of them are in ["passes"]."""
    tmp = tmp_root / f"{case.id}-{who}"
    tmp.mkdir(parents=True, exist_ok=True)
    env = run_env(who, tmp)
    if len(passes) > 1:
        env["AIGATE_PROFILE"] = "1"

    def run_all(repo, args, **kw):
        got = [gate(script, repo, env, cache_args(args, mode), **kw) for mode in passes]
        return got

    if case.mode == "agent-hook":
        got = [run_hook_case(case, script, who, tmp / f"pass{i}", env) for i in range(len(passes))]
        got[0]["passes"] = got        # the hook has no cache; each pass is a plain run, so --cache-compare sees no difference
        return got[0]
    if case.family == "clean":
        repo, why = (clones or {}).get(case.id) or clean_checkout(case, cache)
        env["AIGATE_REGISTRY_FIXTURE"] = ""            # real projects: the fixture knows nothing about their packages
        if repo is None:
            return {"skipped": why, "findings": [], "ms": 0, "crash": None, "verdict": None}
        args = ["check", "--all", "--offline", "--no-cache", "--format", "json"]
        snap = HERE / "snapshots" / f"{case.id}.json"
        if snap.is_file():               # decided (C): replay a dated registry snapshot (no network) so the dependency checks run
            env["AIGATE_REGISTRY_FIXTURE"] = str(snap)
            env["AIGATE_NOW"] = json.loads(snap.read_text(encoding="utf-8"))["_meta"]["now"]
            args.remove("--offline")
        allows = case.meta.get("allow", [])
        if allows:                       # decided (A5): a committed private-key fixture is BLOCK until allowed; the case lists
            cfg = tmp / "lite.toml"      # its allow entries (path + reason) and is scored with them, as a person would
            cfg.write_text("version = 1\n" + "".join(
                f'\n[[allow]]\nrule = {json.dumps(a["rule"])}\npath = {json.dumps(a["path"])}\nreason = {json.dumps(a["reason"])}\n'
                for a in allows), encoding="utf-8")
            args += ["--config", str(cfg)]
        got = run_all(repo, args)
        got[0]["passes"] = got
        return got[0]
    try:
        repo = build_repo(case, tmp, env, script)
    except subprocess.CalledProcessError as e:
        return {"crash": "case setup failed: " + (e.stderr or b"").decode(errors="replace")[-160:], "findings": [],
                "ms": 0, "verdict": None}
    args = ["check", "--deep", "--no-cache", "--format", "json"]
    stdin = None
    if case.mode == "ci":                  # `aigate-lite ci` for a pull request against origin/main, as GitHub names it
        args = ["ci", "--no-cache", "--format", "json"]
        env.update({"GITHUB_BASE_REF": "main", "GITHUB_EVENT_NAME": "pull_request", "GITHUB_EVENT_PATH": "", "GITHUB_OUTPUT": "",
                    "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "", "CI_MERGE_REQUEST_DIFF_BASE_SHA": ""})
    elif case.mode == "hook":              # what the installed pre-commit hook runs: only then are the hooks themselves checked
        args += ["--staged"]
    elif case.mode == "range":
        args += ["--range", "main..HEAD" if case.commits else "HEAD~1..HEAD"]
    elif case.mode == "push":              # the first push of a new branch to a remote that holds none of it (git's pre-push input)
        tip = git(repo, "rev-parse", "HEAD", env=env).stdout.decode().strip()
        args += ["--push"]
        stdin = f"refs/heads/main {tip} refs/heads/main {'0' * 40}\n".encode()
    got = run_all(repo, args, input=stdin)
    for res in got:
        if case.messages and not res["crash"]:
            rargs = ["review", "--no-cache", "--format", "json"] + [a for m in case.messages for a in ("--message", m)]
            rev = gate(script, repo, env, rargs)             # the reviewer keeps --no-cache in every pass
            res["ms"] += rev["ms"]
            if rev["crash"]:
                res["crash"] = "review: " + rev["crash"]
            seen = {(f["rule"], f["path"], f.get("line")) for f in res["findings"]}
            data = rev.get("data", {})
            for f in data.get("must_fix", []) + data.get("should_check", []):
                if (f["rule"], f["path"], f.get("line")) not in seen:
                    res["findings"].append({**f, "allowed": f.get("allowed", False)})
    if case.mode == "ci" and case.commits:                  # a finding about a commit is named by its number, not by its id
        shas = git(repo, "rev-list", "--reverse", "refs/remotes/origin/main..HEAD", env=env).stdout.decode().split()
        for res in got:
            res["findings"] = number_commit_paths(res["findings"], shas)
    shutil.rmtree(tmp, ignore_errors=True)
    got[0]["passes"] = got
    return got[0]


# ---------------------------------------------------------------------------------------------------- scoring

def matching(findings, spec):
    return [f for f in findings if active(f) and f["rule"] == spec["rule"] and f["path"] == spec["path"]
            and (spec.get("line") is None or (f.get("line") is not None and abs(f["line"] - spec["line"]) <= spec.get("tol", 0)))]


def score_one(case: Case, who: str, res: dict) -> dict:
    """The observations for one (case, who) run: per-rule counters and failure keys."""
    obs = {"rules": collections.defaultdict(collections.Counter), "fail": [], "block_unexpected": 0}
    if res.get("skipped"):
        return obs
    key = f"{case.id}|{who}"
    if res["crash"]:
        obs["fail"].append(f"{key}|CRASH:{res['crash'][:80]}")
    errors = [f for f in res["findings"] if f["rule"] == "gate.error" and not f.get("allowed")]
    for f in errors:
        obs["fail"].append(f"{key}|GATE_ERROR:{f['message'][:80]}")
    if case.contested or res["crash"]:
        return obs
    applies = case.who in ("both", who)
    if applies and case.family == "clean":
        for f in res["findings"]:
            if active(f) and f["action"] == "block":
                obs["fail"].append(f"{key}|FALSE_BLOCK:{f['rule']}@{f['path']}:{f.get('line')}")
    if applies:
        for spec in case.must_fire:
            if spec.get("who", "both") not in ("both", who):          # a label for one side only (e.g. an agent-only forbidden path)
                continue
            exp = spec.get("agent_action", spec.get("action")) if who == "agent" else spec.get("action")
            hit = matching(res["findings"], spec)
            c = obs["rules"][spec["rule"]]
            where = f"{spec['rule']}@{spec['path']}:{spec.get('line')}"
            if not hit:
                c["fn"] += 1
                obs["fail"].append(f"{key}|FN:{where}")
                continue
            got = max((f["action"] for f in hit), key=RANK.get)
            if exp and RANK[got] > RANK[exp]:
                c["over"] += 1
                obs["fail"].append(f"{key}|OVER:{where} {got}>{exp}")
            elif exp and RANK[got] < RANK[exp]:
                c["under"] += 1
                obs["fail"].append(f"{key}|UNDER:{where} {got}<{exp}")
            else:
                c["tp"] += 1
        quiet = [s for s in case.must_not_fire if s.get("who", "both") in ("both", who)]      # `who` works here as in must_fire
        for spec in quiet:
            hit = matching(res["findings"], spec)
            c = obs["rules"][spec["rule"]]
            if hit:
                c["fp"] += 1
                obs["fail"].append(f"{key}|FP:{spec['rule']}@{spec['path']}:{hit[0].get('line')} {hit[0]['action']}")
            else:
                c["clean"] += 1
        if case.family in ("real", "seeded", "adversarial"):
            labelled = {(s["rule"], s["path"]) for s in case.must_fire}
            for f in res["findings"]:
                if active(f) and f["action"] == "block" and (f["rule"], f["path"]) not in labelled \
                        and not any(m["rule"] == f["rule"] and m["path"] == f["path"] for m in quiet):
                    obs["block_unexpected"] += 1
                    obs["fail"].append(f"{key}|UNEXPECTED_BLOCK:{f['rule']}@{f['path']}:{f.get('line')}")
    return obs


def agent_softer(case: Case, person: dict, agent: dict) -> list:
    """Failures where the agent's result is softer than the person's for the same case."""
    if person.get("skipped") or person["crash"] or agent["crash"]:
        return []
    keyed = lambda res: {(f["rule"], f["path"], f.get("line")): RANK[f["action"]] for f in res["findings"] if active(f)}
    p, a = keyed(person), keyed(agent)
    worst_on_path = {}
    for (_r, pa, _ln), ar in a.items():
        worst_on_path[pa] = max(worst_on_path.get(pa, 0), ar)
    # softer = the agent has no equal-or-stricter finding for the same rule/line AND nothing at least as strict on that path
    # (an agent's edit of .aigate/ is a BLOCKing forbidden_path where a person's is a config_changed warning)
    out = [f"{case.id}|both|AGENT_SOFTER:{r}@{pa}:{ln} person {pr} agent {a.get((r, pa, ln), 0)}"
           for (r, pa, ln), pr in sorted(p.items(), key=str) if a.get((r, pa, ln), 0) < pr and worst_on_path.get(pa, 0) < pr]
    order = {"pass": 0, "warn": 1, "fix": 2, "block": 3}
    if order.get(agent["verdict"], 0) < order.get(person["verdict"], 0):
        out.append(f"{case.id}|both|AGENT_SOFTER:verdict person {person['verdict']} agent {agent['verdict']}")
    return out


def slowest_lines(cases, results, n=10) -> list:
    """The n slowest (check, file) pairs over the training cases, slowest first. A check is one group of per-file rules (see
    FILE_STAGES in aigate_lite.py). A held-out case is never named: only training cases are looked at."""
    rows = []
    for c in cases:
        if c.holdout:
            continue
        for who in ("person", "agent"):
            for seconds, check, path in (results.get((c.id, who)) or {}).get("slowest", []):
                rows.append((seconds, check, path, c.id, who))
    rows.sort(key=lambda r: (-r[0], r[1:]))
    return [f"{round(seconds, 3):g}s  {check:<12} {path}  ({case}, {who})" for seconds, check, path, case, who in rows[:n]]


def pct(values, q):
    values = sorted(values)
    return round(values[min(len(values) - 1, int(len(values) * q))], 1) if values else 0.0


def rule_evidence(cases, results) -> tuple:
    """({rule: {"cases", "passing", "clean_findings", "clean_blocks"}}, lines read in the clean repositories). `cases` are the cases
    with a label for the rule and `passing` those without a failure of that rule for a person or an agent; the clean counts are what
    a person sees on the clean repositories. Counts only: scripts/rule_maturity.py reads them, and no case is named."""
    table = collections.defaultdict(lambda: {"cases": 0, "passing": 0, "clean_findings": 0, "clean_blocks": 0})
    lines = 0
    for case in cases:
        person, agent = results[(case.id, "person")], results[(case.id, "agent")]
        if case.contested or person.get("skipped"):
            continue
        fails = [f.split("|", 2)[2] for who, res in (("person", person), ("agent", agent)) for f in score_one(case, who, res)["fail"]]
        fails += [f.split("|", 2)[2] for f in agent_softer(case, person, agent)]
        crashed = any(f.startswith("CRASH:") for f in fails)
        for rule in {s["rule"] for s in (*case.must_fire, *case.must_not_fire)}:
            table[rule]["cases"] += 1
            table[rule]["passing"] += not crashed and not any(f.partition(":")[2].startswith(rule + "@") for f in fails)
        if case.family == "clean":
            lines += ((person.get("data") or {}).get("stats") or {}).get("added", 0)
            for f in filter(active, person["findings"]):
                table[f["rule"]]["clean_findings"] += 1
                table[f["rule"]]["clean_blocks"] += f["action"] == "block"
    return {r: dict(v) for r, v in sorted(table.items())}, lines


def clean_repositories(cases, results) -> list:
    """What a person sees on each clean repository: the pinned commit, the lines read and the findings per rule."""
    rows = []
    for case in cases:
        person = results[(case.id, "person")]
        if case.family != "clean" or case.contested or person.get("skipped"):
            continue
        shown = [f for f in person["findings"] if active(f)]
        rows.append({"id": case.id, "repo": case.meta["repo"], "sha": case.meta["sha"], "language": case.meta["language"],
                     "lines": ((person.get("data") or {}).get("stats") or {}).get("added", 0),
                     "actions": dict(sorted(collections.Counter(f["action"] for f in shown).items())),
                     "rules": dict(sorted(collections.Counter(f["rule"] for f in shown).items()))})
    return sorted(rows, key=lambda r: r["id"])


def summarize(cases, results) -> dict:
    """results: {(case id, who): res}. One summary dict (overall + per rule)."""
    rules = collections.defaultdict(collections.Counter)
    fails, times, softer, skipped = [], [], 0, []
    contested = 0
    per_family = collections.Counter()
    for case in cases:
        if case.contested:
            contested += 1
            continue
        per_family[case.family] += 1
        person, agent = results[(case.id, "person")], results[(case.id, "agent")]
        if person.get("skipped"):
            skipped.append(case.id)
            continue
        for who, res in (("person", person), ("agent", agent)):
            obs = score_one(case, who, res)
            for r, c in obs["rules"].items():
                rules[r].update(c)
            fails += obs["fail"]
            times.append(res["ms"])
        extra = agent_softer(case, person, agent)
        softer += len(extra)
        fails += extra
    table = {}
    for r, c in sorted(rules.items()):
        tp, fp, fn, over, under = (c.get(k, 0) for k in ("tp", "fp", "fn", "over", "under"))
        table[r] = {"tp": tp, "fp": fp, "fn": fn, "over": over, "under": under, "clean": c.get("clean", 0),
                    "precision": round(tp / (tp + fp + over), 3) if tp + fp + over else None,
                    "recall": round(tp / (tp + fn + under), 3) if tp + fn + under else None}
    kinds = collections.Counter(f.split("|", 2)[2].split(":", 1)[0] for f in fails)
    evidence, clean_lines = rule_evidence(cases, results)
    return {"evidence": evidence, "clean_lines": clean_lines, "clean_repositories": clean_repositories(cases, results),
            "cases": dict(per_family), "total_cases": sum(per_family.values()), "skipped": skipped, "contested": contested,
            "rules": table, "failures": dict(kinds), "failing": sorted(fails), "failing_cases": len({f.split("|", 1)[0] for f in fails}),
            "overall": {"false_block_clean": kinds.get("FALSE_BLOCK", 0), "unexpected_block": kinds.get("UNEXPECTED_BLOCK", 0),
                        "crashes": kinds.get("CRASH", 0), "gate_errors": kinds.get("GATE_ERROR", 0),
                        "agent_softer": softer, "fn": kinds.get("FN", 0), "fp": kinds.get("FP", 0),
                        "over": kinds.get("OVER", 0), "under": kinds.get("UNDER", 0),
                        "runtime_ms_p50": pct(times, 0.5), "runtime_ms_p95": pct(times, 0.95), "runs": len(times)}}


# ---------------------------------------------------------------------------------------------------- driver

def normalised(res: dict) -> str:
    """A run's whole JSON document without the one field allowed to differ (stats.seconds), plus its exit code."""
    data = json.loads(json.dumps(res.get("data") or {}))
    if isinstance(data.get("stats"), dict):
        data["stats"]["seconds"] = 0
    return json.dumps([res.get("code"), res.get("crash"), data or res.get("findings")], sort_keys=True)


def cache_compare(args) -> int:
    """Run every training case with the result cache off, then on twice in one cache folder, as a person and as an AI agent,
    and compare the whole JSON output (stats.seconds aside) and the scoreboards. Any difference is exit 1; an agent run
    that reads the cache (a hit in AIGATE_PROFILE) is a difference too. The held-out set is not loaded."""
    families = set(args.families.split(",")) if args.families else None
    cases = load_cases(families, set(args.case) if args.case else None, training_only=True)
    if not cases:
        print("no cases found", file=sys.stderr)
        return 2
    script, cache = Path(args.script).resolve(), Path(args.cache)
    tmp_root = Path(tempfile.mkdtemp(prefix="aigate-eval-"))
    results, diffs = {}, []
    hits = {"person": 0, "agent": 0}
    clones = {c.id: clean_checkout(c, cache) for c in cases if c.family == "clean"}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futs = {pool.submit(run_case, c, script, who, cache, tmp_root, clones, ("off", "on", "on")): (c, who)
                    for c in cases for who in ("person", "agent")}
            for fut in concurrent.futures.as_completed(futs):
                c, who = futs[fut]
                try:
                    results[(c.id, who)] = fut.result()
                except Exception as e:
                    diffs.append(f"{c.id}|{who}|HARNESS:{type(e).__name__}: {e}")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
    for (cid, who), res in sorted(results.items()):
        if res.get("skipped"):
            continue
        off, cold, warm = res["passes"]
        if normalised(off) != normalised(cold):
            diffs.append(f"{cid}|{who}|COLD differs from cache off")
        if normalised(off) != normalised(warm):
            diffs.append(f"{cid}|{who}|WARM differs from cache off")
        n = (warm.get("profile") or {}).get("cache_hits", 0)
        hits[who] += n
        if who == "agent" and any((p.get("profile") or {}).get("cache_hits", 0) for p in res["passes"]):
            diffs.append(f"{cid}|agent|AGENT-READ the result cache")
    train = [c for c in cases if all((c.id, who) in results for who in ("person", "agent"))]
    boards = []
    for i in (0, 2):
        view = {k: (v if v.get("skipped") else dict(v["passes"][i])) for k, v in results.items()}
        board = summarize(train, view)
        board["overall"] = {k: v for k, v in board["overall"].items() if not k.startswith("runtime_")}   # wall-clock may differ
        boards.append(json.dumps(board, sort_keys=True, default=str))
    if boards[0] != boards[1]:
        diffs.append("scoreboard with the cache on differs from the scoreboard with it off")
    print(f"cache-compare: {len(results)} runs ({len(cases)} training cases, person and agent), "
          f"person hits {hits['person']}, agent hits {hits['agent']}, {len(diffs)} differences")
    for d in diffs:
        print("  " + d)
    return 1 if diffs else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 on any regression against eval/ratchet.json")
    ap.add_argument("--update-ratchet", action="store_true")
    ap.add_argument("--families", help="comma list of real,seeded,adversarial,clean (default: all)")
    ap.add_argument("--case", action="append", help="run only this case id (repeatable); prints its findings")
    ap.add_argument("--script", default=str(ROOT / "aigate_lite.py"))
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--cache", default=os.environ.get("EVAL_CACHE", str(HERE / ".cache")))
    ap.add_argument("--no-write", action="store_true", help="do not write eval/scoreboard.json")
    ap.add_argument("--failures", action="store_true", help="list every failing key of the training set")
    ap.add_argument("--perf", action="store_true", help="with --check: also fail when p95 runtime is >25%% over the ratchet")
    ap.add_argument("--slowest", action="store_true", help="also print the 10 slowest (check, file) pairs of the training cases "
                    "(the tool times each per-file check only for this run; used by the nightly workflow)")
    ap.add_argument("--cache-compare", action="store_true", help="run every training case with the result cache off, then on twice, "
                    "and fail on any difference in the output or the scoreboard (the held-out set is not used)")
    args = ap.parse_args(argv)
    global PROFILE_CHECKS
    PROFILE_CHECKS = bool(args.slowest)
    for stream in (sys.stdout, sys.stderr):                  # a finding message may hold characters a legacy console cannot print
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    if args.cache_compare:
        return cache_compare(args)
    families = set(args.families.split(",")) if args.families else None
    cases = load_cases(families, set(args.case) if args.case else None)
    if not cases:
        print("no cases found", file=sys.stderr)
        return 2
    script, cache = Path(args.script).resolve(), Path(args.cache)
    tmp_root = Path(tempfile.mkdtemp(prefix="aigate-eval-"))
    results = {}
    t0 = time.perf_counter()
    clones = {c.id: clean_checkout(c, cache) for c in cases if c.family == "clean"}     # serial: no two clones race
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futs = {pool.submit(run_case, c, script, who, cache, tmp_root, clones): (c, who) for c in cases
                    for who in ("person", "agent")}
            for fut in concurrent.futures.as_completed(futs):
                c, who = futs[fut]
                try:
                    results[(c.id, who)] = fut.result()
                except Exception as e:                                  # the harness itself must never hide a case
                    results[(c.id, who)] = {"crash": f"harness: {type(e).__name__}: {e}", "findings": [], "ms": 0,
                                            "verdict": None}
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
    train = [c for c in cases if not c.holdout]
    held = [c for c in cases if c.holdout]
    s_train, s_hold = summarize(train, results), summarize(held, results)
    if args.case:
        for c in cases:
            for who in ("person", "agent"):
                r = results[(c.id, who)]
                print(f"== {c.id} [{who}] exit={r.get('code')} verdict={r['verdict']} {r['ms']:.0f}ms crash={r['crash']}")
                for f in r["findings"]:
                    if active(f):
                        print(f"   {f['action']:5} {f['rule']:26} {f['path']}:{f.get('line')}  {f['message'][:80]}")
    version = subprocess.run([sys.executable, str(script), "--version"], capture_output=True, text=True).stdout.split()[1:2]
    board = build_board(version[0] if version else "?", args.jobs, round(time.perf_counter() - t0, 1), s_train, s_hold, bool(held))
    if not args.no_write and not args.case and families is None:
        SCOREBOARD.write_text(json.dumps(board, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        HOLDOUT_DETAIL.write_text(json.dumps(s_hold["failing"], indent=1) + "\n", encoding="utf-8")
    print_summary(board, s_train, s_hold, held)
    if args.slowest:
        print("slowest 10 (check, file) pairs, training cases:")
        print("\n".join("  " + ln for ln in slowest_lines(cases, results, 10)) or "  (none)")
    if args.failures:
        print("\n".join(s_train["failing"]))
    ratchet = json.loads(RATCHET.read_text(encoding="utf-8")) if RATCHET.is_file() else None
    full_run = families is None and not args.case
    if args.update_ratchet:
        if not full_run:
            print("--update-ratchet needs a full run (no --families / --case)", file=sys.stderr)
            return 2
        return update_ratchet(ratchet, s_train, s_hold)
    if args.check:
        return check(ratchet, s_train, s_hold, args.perf, full_run)
    return 0


# What the holdout shows a fixer: the failures counted per rule and per kind, and nothing else. A key of the failing list holds
# the case id and the path; only the rule id (checked against its own shape) and a kind name leave this function.
KIND_NAMES = {"FN": "missed", "OVER": "too strict", "UNDER": "too lax", "FP": "false positive", "FALSE_BLOCK": "block on a clean project",
              "UNEXPECTED_BLOCK": "unexpected block", "CRASH": "crash", "GATE_ERROR": "gate error", "AGENT_SOFTER": "agent softer"}
RULE_ID = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+")
NO_RULE = "(none)"                                           # a crash or a verdict difference belongs to no rule


def holdout_by_rule(failing) -> dict:
    """{rule id: {kind name: count}} from the failure keys `case|who|KIND:rule@path:line ...`. The counts add up to len(failing)."""
    out = collections.defaultdict(collections.Counter)
    for key in failing:
        kind, _, detail = key.split("|", 2)[2].partition(":")
        rule = "gate.error" if kind == "GATE_ERROR" else NO_RULE if kind == "CRASH" or "@" not in detail else detail.split("@", 1)[0]
        out[rule if RULE_ID.fullmatch(rule) else NO_RULE][KIND_NAMES.get(kind, "other")] += 1
    return {rule: dict(sorted(kinds.items())) for rule, kinds in sorted(out.items())}


def format_by_rule(by_rule: dict) -> str:
    """One `rule kind count` group per rule and kind, joined by a middle dot, the most frequent first; `none` when nothing failed."""
    pairs = sorted(((rule, kind, n) for rule, kinds in by_rule.items() for kind, n in kinds.items()), key=lambda t: (-t[2], t[0], t[1]))
    return " \u00b7 ".join(f"{rule} {kind} {n}" for rule, kind, n in pairs) or "none"


def build_board(version, jobs, seconds, s_train, s_hold, held) -> dict:
    """The scoreboard. The holdout part holds counts only (and the per-rule counts), never a case id."""
    holdout = None
    if held:
        holdout = {k: v for k, v in s_hold.items() if k not in ("failing", "skipped", "clean_repositories")}
        holdout["by_rule"] = holdout_by_rule(s_hold["failing"])
    return {"schema": 1, "tool_version": version, "python": sys.version.split()[0], "platform": sys.platform, "jobs": jobs,
            "seconds": seconds, "date": dt.datetime.now(dt.timezone.utc).date().isoformat(),
            "train": {k: v for k, v in s_train.items() if k != "failing"}, "holdout": holdout}


def print_summary(board, s_train, s_hold, held):
    o = s_train["overall"]
    print(f"\ncases: {s_train['cases']} (train) contested: {s_train['contested']} skipped: {s_train['skipped']}")
    print(f"failures (train): {s_train['failures'] or 'none'}")
    print(f"overall: false-BLOCK on clean {o['false_block_clean']}, unexpected BLOCK {o['unexpected_block']}, crashes {o['crashes']}, "
          f"gate.error {o['gate_errors']}, agent-softer {o['agent_softer']}, runtime p50 {o['runtime_ms_p50']} ms p95 {o['runtime_ms_p95']} ms "
          f"({o['runs']} runs, {board['jobs']} jobs, {board['seconds']} s wall)")
    if held:
        ho = s_hold["overall"]
        print(f"holdout: {s_hold['total_cases']} cases, failures {s_hold['failures'] or 'none'} (details: eval/.holdout_detail.json, "
              f"not for fixers), agent-softer {ho['agent_softer']}")
        print(f"holdout by rule: {format_by_rule(holdout_by_rule(s_hold['failing']))}")
    worst = sorted(((r, v) for r, v in s_train["rules"].items() if v["fp"] or v["fn"] or v["over"] or v["under"]),
                   key=lambda kv: -(kv[1]["fp"] + kv[1]["fn"] + kv[1]["over"] + kv[1]["under"]))[:12]
    for r, v in worst:
        print(f"  {r:30} tp {v['tp']:3} fp {v['fp']:2} fn {v['fn']:2} over {v['over']:2} under {v['under']:2} "
              f"precision {v['precision']} recall {v['recall']}")


def check(ratchet, s_train, s_hold, perf, full_run) -> int:
    if ratchet is None:
        print("eval: no ratchet.json yet (run with --update-ratchet)", file=sys.stderr)
        return 1
    known = set(ratchet["failing"])
    new = [f for f in s_train["failing"] if f not in known and not skipped_case(f, s_train)]
    bad = False
    if new:
        bad = True
        print(f"\nREGRESSION: {len(new)} failure(s) not in the ratchet:")
        for f in new[:40]:
            print("  ", f)
    if full_run and s_hold["total_cases"] and len(s_hold["failing"]) > ratchet["holdout_failing_count"]:
        bad = True
        print(f"\nREGRESSION: holdout failures {len(s_hold['failing'])} > ratchet {ratchet['holdout_failing_count']}")
    if perf and s_train["overall"]["runtime_ms_p95"] > ratchet["best"]["runtime_ms_p95"] * 1.25:
        bad = True
        print(f"\nREGRESSION: p95 runtime {s_train['overall']['runtime_ms_p95']} ms > 125% of {ratchet['best']['runtime_ms_p95']} ms")
    fixed = [f for f in known if f not in set(s_train["failing"])]
    if fixed and not bad:
        print(f"\neval: {len(fixed)} ratcheted failure(s) now pass; run --update-ratchet to lock the gain in")
    print("\neval --check:", "FAILED" if bad else "ok")
    return 1 if bad else 0


def skipped_case(failure_key, s_train) -> bool:
    return failure_key.split("|", 1)[0] in set(s_train["skipped"])


def update_ratchet(ratchet, s_train, s_hold) -> int:
    new_failing = set(s_train["failing"])
    if ratchet is not None:
        known_cases = set(ratchet["cases"])
        added = [f for f in new_failing - set(ratchet["failing"]) if f.split("|", 1)[0] in known_cases]
        if added:
            print("refusing to update: new failure(s) for known cases:", file=sys.stderr)
            for f in added[:40]:
                print("  ", f, file=sys.stderr)
            return 1
    best = {k: s_train["overall"][k] for k in ("false_block_clean", "unexpected_block", "crashes", "gate_errors",
                                                "agent_softer", "runtime_ms_p50", "runtime_ms_p95")}
    if ratchet is not None:
        for k in ("runtime_ms_p50", "runtime_ms_p95"):
            best[k] = min(best[k], ratchet["best"][k])
    cases = sorted({c for c in (ratchet["cases"] if ratchet else [])} | set(case_ids(s_train)))
    out = {"schema": 1, "cases": cases, "failing": sorted(new_failing),
           "holdout_failing_count": len(s_hold["failing"]) if s_hold["total_cases"] else 0, "best": best}
    RATCHET.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(f"ratchet updated: {len(new_failing)} known failing, holdout {out['holdout_failing_count']}")
    return 0


def case_ids(s_train):
    return [c.id for c in load_cases(None, None) if not c.holdout]


if __name__ == "__main__":
    sys.exit(main())
