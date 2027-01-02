"""Shared by tests/test_trailer_flow.py and tests/test_bypass_flow.py: real hooks and real commits, a reference copy of the
change id (written from the documented grammar, not imported from the tool), and `ci` runs over a topic branch."""
import hashlib
import json
import re
import subprocess
import sys

from cache_helpers import clean_env
from conftest import SCRIPT, aigate

LINE = re.compile(r"^Aigate-Lite: (\d+\.\d+\.\d+\S*) (pass|warn) (human|agent|agent=[a-z][a-z0-9-]{0,31}) "
                  r"sha256:([0-9a-f]{32})(,[0-9a-f]{32})?$")
CLEAN = "def add(a, b):\n    return a + b\n"
EVAL = "def f(y):\n    return " + "ev" + "al(y)\n"            # built at run time: this file is scanned by the repository's own gate
BREAKPOINT = "def f():\n    " + "break" + "point()\n"
TODO = "def f():\n    return 1  # " + "TO" + "DO later\n"
CLAUDE = "Co-Authored-By: Claude <noreply@anthropic.com>"
NEUTRAL = ("CI", "GITHUB_ACTIONS", "GITHUB_BASE_REF", "GITHUB_HEAD_REF", "GITHUB_EVENT_NAME", "GITHUB_EVENT_PATH", "GITHUB_OUTPUT",
           "GITLAB_CI", "CI_PIPELINE_SOURCE", "CI_MERGE_REQUEST_TARGET_BRANCH_NAME", "CI_MERGE_REQUEST_DIFF_BASE_SHA",
           "CI_MERGE_REQUEST_TARGET_BRANCH_SHA", "AIGATE_NO_COMMANDS", "AIGATE_PROVENANCE", "AIGATE_SKIP", "AIGATE_AGENT",
           "AI_AGENT", "CLAUDECODE", "GEMINI_CLI", "CODEX_THREAD_ID", "CURSOR_AGENT", "OPENCODE", "CLINE_ACTIVE")


def long_function(n=70):
    return "def long_fn(x):\n" + "".join(f"    x = x + {i}\n" for i in range(n)) + "    return x\n"


def env(repo, **extra):
    """The environment of a person's run outside CI: the CI variables and every agent variable set empty (repo.run() and
    repo.git() merge this over the runner's own environment)."""
    return clean_env(repo, **{**{k: "" for k in NEUTRAL}, **extra})


def install(repo, *flags):
    proc = repo.run("install", *flags, env=env(repo))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc


def stage(repo, files):
    for rel, text in files.items():
        repo.write(rel, text)
    repo.add()


def commit(repo, message, *flags, files=None, **extra):
    """`git commit` with the hooks (stage `files` first); returns the completed process, never raises."""
    if files:
        stage(repo, files)
    return repo.git("commit", "-q", *flags, "-m", message, env=env(repo, **extra), check=False)


def message(repo, rev="HEAD") -> str:
    return repo.git("log", "-1", "--format=%B", rev).stdout


def lines_of(text):
    return [ln for i, ln in enumerate(text.splitlines()) if i and ln.lower().startswith("aigate-lite:") and ln[12:13] == " " and ln[13:14].isdigit()]


def parse(line):
    m = LINE.match(line)
    assert m, f"not a trailer: {line!r}"
    version, verdict, who, first, rest = m.groups()
    return {"version": version, "verdict": verdict, "who": who, "hashes": [first] + ([rest[1:]] if rest else [])}


def the_trailer(repo, rev="HEAD"):
    found = lines_of(message(repo, rev))
    assert len(found) == 1, found
    return parse(found[0])


def marker(repo):
    return repo.path / ".git" / "aigate" / "trailer.json"


def git_dir(repo):
    return repo.path / ".git"


# ---- a reference copy of change id v1 and the trailer hash, from the documented grammar ----------------------------------

DIFF_FLAGS = ["-p", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--full-index", "--text", "-U0",
              "--inter-hunk-context=0", "--diff-algorithm=myers", "--no-indent-heuristic", "--ignore-submodules=none",
              "--submodule=short", "--src-prefix=a/", "--dst-prefix=b/"]
MODE_LINES = (b"new file mode ", b"deleted file mode ", b"old mode ", b"new mode ")


def ref_digest(lines) -> str:
    """Change id v1 of the lines (bytes, each with its newline) of the pinned diff."""
    sections, current, body = [], None, False
    for line in lines:
        if line.startswith(b"diff --git "):
            current, body = [line.rstrip(b"\n"), []], False
            sections.append(current)
        elif current is None:
            continue
        elif not body and line.startswith(b"@@"):
            body = True
        elif body and line.startswith(b"@@"):
            continue
        elif body:
            current[1].append(line)
        elif line.startswith(MODE_LINES):
            current[1].append(line)
    digests = []
    for header, kept in sorted(sections, key=lambda s: s[0]):
        digests.append(hashlib.sha256(header + b"\0" + b"".join(kept)).digest())
    return hashlib.sha256(b"".join(digests)).hexdigest()


def ref_trailer_hash(config_blob: str, change_id: str) -> str:
    return hashlib.sha256(b"aigate-lite trailer v1\0" + config_blob.encode() + b"\0" + change_id.encode()).hexdigest()[:32]


def ref_change_id(repo, parent: str, commit_id=None) -> str:
    """The change id of the index (commit_id None) or of a commit, against `parent` (a commit id or the empty tree)."""
    base = {k: v for k, v in repo.env.items() if k not in ("GIT_EXTERNAL_DIFF", "GIT_DIFF_OPTS")}
    cmd = ["git", "-c", "core.quotePath=true"]
    cmd += ["diff-tree", *DIFF_FLAGS, parent, commit_id] if commit_id else ["diff-index", "--cached", *DIFF_FLAGS, parent, "--"]
    out = subprocess.run(cmd, cwd=repo.path, env=base, capture_output=True, check=True).stdout
    return ref_digest(out.splitlines(keepends=True) if out else [])


def config_blob(repo, rev="HEAD") -> str:
    proc = repo.git("rev-parse", "--verify", "-q", f"{rev}:.aigate/lite.toml", check=False)
    return proc.stdout.strip() if proc.returncode == 0 else "none"


def empty_tree(repo) -> str:
    return repo.git("hash-object", "-t", "tree", "--stdin", input="").stdout.strip()


def expected_hash(repo, commit_id="HEAD") -> str:
    """The trailer hash of a commit made with the parent's config: reference change id + the parent's config blob."""
    sha = repo.git("rev-parse", commit_id).stdout.strip()
    parents = repo.git("rev-list", "--parents", "-n1", sha).stdout.split()[1:]
    parent = parents[0] if parents else empty_tree(repo)
    cfg = config_blob(repo, parents[0]) if parents else "none"
    return ref_trailer_hash(cfg, ref_change_id(repo, parent, sha))


# ---- a topic branch against origin/main, and `ci` over it -----------------------------------------------------------------

def topic(repo):
    """main (with README.md) is what origin/main points at; the work goes on the branch `topic`."""
    repo.git("update-ref", "refs/remotes/origin/main", "main")
    repo.git("checkout", "-q", "-b", "topic")


def ci(repo, *args, **extra):
    return repo.run("ci", "--offline", "--color", "never", *args, env=env(repo, GITHUB_BASE_REF="main", **extra))


def ci_json(repo, *args, **extra):
    proc = ci(repo, "--format", "json", *args, **extra)
    assert proc.returncode in (0, 1), proc.stderr + proc.stdout
    data = json.loads(proc.stdout)
    data["code"], data["stderr"] = proc.returncode, proc.stderr
    return data


def trailer_findings(data):
    return [f for f in data["findings"] if f["rule"] in ("gate.bypassed", "gate.trailer_mismatch")]


def content_findings(data):
    return sorted((f["rule"], f["path"], f["line"], f["action"]) for f in data["findings"]
                  if f["rule"] not in ("gate.bypassed", "gate.trailer_mismatch"))


def sha12(repo, rev="HEAD") -> str:
    return repo.git("rev-parse", rev).stdout.strip()[:12]


def check_commit_msg(repo, path, **extra):
    """Run the hidden hook command by hand on a message file."""
    return repo.run("check", "--commit-msg", str(path), env=env(repo, **extra))


def index_binding(repo):
    """What a marker is bound to besides HEAD: the digest of the staged entries (`aigate.index_key`), listed with git here."""
    head = repo.git("rev-parse", "--verify", "-q", "HEAD", check=False).stdout.strip() or empty_tree(repo)
    raw = repo.git(*aigate.DIFF_OPTS, "--raw", "-z", "--no-abbrev", "--cached", head).stdout
    return aigate.index_key(aigate.parse_raw(raw))


def write_marker(repo, **fields):
    """A marker as the pre-commit check writes it, bound to the HEAD and index tree of this moment."""
    head = repo.git("rev-parse", "--verify", "-q", "HEAD", check=False).stdout.strip()
    doc = {"v": 1, "version": aigate.__version__, "head": head, "tree": index_binding(repo), "verdict": "pass", "who": "human", "agent": None,
           "cfg": "none", "time": int(__import__("time").time())}
    doc.update(fields)
    path = marker(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    return doc


PY = sys.executable
SCRIPT_PATH = str(SCRIPT)
