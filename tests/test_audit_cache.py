"""The audit result cache: on by default for `audit` and `check --all`, signed per entry, never used by an AI agent, and
never visible in the output. Every test runs the real command line in a throw-away repository with its own cache folder."""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

from cache_helpers import (AWS, CLEAN, OPT_IN, PASSWORD, audit_json, class_a_fixture, clean_env, commit_all, forge,
                           many_clean_files, normalise, run_tool, secret_forms, shard_files, snapshot)
from conftest import SCRIPT, aigate, child_encoding, decode_output, find

AGENT_ENVS = [{"AIGATE_PROVENANCE": "agent"}, {"CLAUDECODE": "1"}]


def cache_dir(repo):
    return repo.env["AIGATE_CACHE_DIR"]


def run_script(repo, script, *args, env=None):
    """Like run_tool, with another copy of the tool (a patched version or source)."""
    full = {**clean_env(repo), "AIGATE_PROFILE": "1", **(env or {})}
    proc = subprocess.run([sys.executable, str(script), *args], cwd=repo.path, env=full, capture_output=True)
    enc = child_encoding(full)
    out, err = decode_output(proc.stdout, enc), decode_output(proc.stderr, enc)
    prof = {}
    for line in err.splitlines():
        if line.startswith("aigate-profile: "):
            prof = json.loads(line[len("aigate-profile: "):])
    assert proc.returncode in (0, 1), err
    return json.loads(out), prof


def tracked_files(repo):
    return [p for p in repo.git("ls-files").stdout.splitlines() if p]


# ---------------------------------------------------------------------------------------------- the behaviour (spec 1, 2)

def test_second_audit_from_cache_same_json(repo):
    commit_all(repo, many_clean_files())
    first_text = run_tool(repo, "audit", "--color", "never")[0].stdout
    second_text = run_tool(repo, "audit", "--color", "never")[0].stdout
    assert "from cache" not in first_text
    m = re.search(r"\((\d+) files? from cache\)", second_text)
    assert m and int(m.group(1)) == len(tracked_files(repo)), second_text
    off, _ = audit_json(repo, "--no-cache")
    shutil.rmtree(cache_dir(repo))
    cold, p1 = audit_json(repo)
    warm, p2 = audit_json(repo)
    assert p1.get("cache_hits", 0) == 0 and p2.get("cache_hits", 0) > 0
    assert normalise(cold) == normalise(warm) == normalise(off)
    assert "cache" not in json.dumps(warm).lower()                  # nothing about the cache reaches the JSON


def test_only_edited_file_recomputed(repo):
    commit_all(repo, many_clean_files())
    audit_json(repo)
    _, warm = audit_json(repo)
    assert warm.get("cache_hits", 0) > 0 and not warm.get("cache_miss_paths")
    repo.write("app/mod03.py", "import json\n\n\ndef dump_3(x):\n    return json.dumps([x, 33])\n")
    repo.commit("edit one file")
    _, prof = audit_json(repo)
    assert prof.get("cache_miss_paths") == ["app/mod03.py"] and prof["cache_hits"] > 0


# ---------------------------------------------------------------------------------------------- the key (spec 3)

def _patched_copy(tmp_path, how):
    copy = tmp_path / f"aigate_{how}.py"
    shutil.copy(SCRIPT, copy)
    if how == "version":
        text = copy.read_text(encoding="utf-8").replace(f'__version__ = "{aigate.__version__}"', '__version__ = "9.9.9"')
        copy.write_text(text, encoding="utf-8", newline="\n")
    else:
        with open(copy, "a", encoding="utf-8", newline="\n") as fh:
            fh.write("# a different build\n")
    return copy


KEY_PARTS = {
    "version": {"script": "version"},
    "source-byte": {"script": "source"},
    "rule-action": {"toml": '[rules]\n"code.todo" = "block"\n'},
    "preset": {"toml": 'preset = "strict"\n'},
    "strict": {"args": ["--strict"]},
    "offline-flag": {"args": ["--offline"]},
    "offline-env": {"env": {"AIGATE_OFFLINE": "1"}},
    "deep": {"command": ["check", "--all", "--deep", "--format", "json"]},
}


@pytest.mark.parametrize("part", sorted(KEY_PARTS))
def test_key_part_change_is_full_miss(repo, tmp_path, part):
    commit_all(repo, {**many_clean_files(6), ".aigate/lite.toml": '[gate]\nfail_closed = true\ncache = "audit"\n'})
    audit_json(repo)
    _, warm = audit_json(repo)
    assert warm.get("cache_hits", 0) > 0                                      # the cache is engaged for the unchanged run
    how = KEY_PARTS[part]
    if "toml" in how:
        commit_all(repo, {".aigate/lite.toml": how["toml"] + "\n" + OPT_IN}, "change the config")   # still opted in
    command = how.get("command") or ["audit", "--format", "json", *how.get("args", [])]
    if "script" in how:
        res, prof = run_script(repo, _patched_copy(tmp_path, how["script"]), *command)
    else:
        proc, prof = run_tool(repo, *command, env=how.get("env"))
        assert proc.returncode in (0, 1), proc.stderr
        res = json.loads(proc.stdout)
    assert res["findings"] is not None and prof.get("cache_hits", 0) == 0, part


@pytest.mark.parametrize("env", AGENT_ENVS)
def test_provenance_is_part_of_the_key_and_an_agent_uses_nothing(repo, env):
    commit_all(repo, many_clean_files(6))
    audit_json(repo)
    audit_json(repo)
    before = snapshot(cache_dir(repo))
    _, agent = audit_json(repo, env=env)
    assert agent.get("cache_hits", 0) == 0 and snapshot(cache_dir(repo)) == before   # reads nothing, writes nothing
    _, person = audit_json(repo)
    assert person.get("cache_hits", 0) > 0 and snapshot(cache_dir(repo)) == before   # the person's entries are intact


def test_cache_settings_do_not_invalidate(repo):
    commit_all(repo, {**many_clean_files(6), ".aigate/lite.toml": '[gate]\ncache = "audit"\ncache_max_mb = 50\n'})
    audit_json(repo)
    _, warm = audit_json(repo)
    assert warm.get("cache_hits", 0) > 0
    commit_all(repo, {".aigate/lite.toml": '[gate]\ncache = "audit"\ncache_max_mb = 10\n'}, "smaller cap")
    _, prof = audit_json(repo)
    assert prof.get("cache_hits", 0) > 0 and prof.get("cache_miss_paths") == [".aigate/lite.toml"]


# ---------------------------------------------------------------------------------------------- cross-file rules (spec 4)

DUP_BODY = "".join(f"    value_{i} = compute_{i}(arg) + {i}\n" for i in range(12))


def test_cross_file_duplicate_after_other_file_edit(repo):
    commit_all(repo, {"a/first.py": f"def one(arg):\n{DUP_BODY}", "b/second.py": f"def two(arg):\n{DUP_BODY}"})
    cold, _ = audit_json(repo, "--strict")
    warm, prof = audit_json(repo, "--strict")
    assert find(warm, "code.duplicate_block") and prof.get("cache_hits", 0) > 0
    repo.write("a/first.py", "def one(arg):\n    return arg\n")                  # the OTHER file changes; b/second.py does not
    repo.commit("edit the other copy")
    after, prof = audit_json(repo, "--strict")
    off, _ = audit_json(repo, "--strict", "--no-cache")
    assert not find(after, "code.duplicate_block") and normalise(after) == normalise(off)
    assert prof.get("cache_hits", 0) > 0 and "b/second.py" not in prof.get("cache_miss_paths", [])


def test_api_deep_after_other_file_edit(repo):
    commit_all(repo, {"app/__init__.py": "", "app/utils.py": "def parse_date(text):\n    return text\n"})
    repo.write("app/h.py", "from app.utils import parse_date\n\n\ndef use(x):\n    return parse_date(x)\n")
    repo.add()
    args = ("check", "--deep", "--cache", "--offline", "--format", "json")
    for _ in range(2):
        warm, prof = run_tool(repo, *args)
    assert json.loads(warm.stdout)["verdict"] in ("pass", "warn") and prof.get("cache_hits", 0) > 0
    repo.write("app/utils.py", "def parse_when(text):\n    return text\n")        # app/h.py is unchanged, its import is now wrong
    repo.add()
    after, prof = run_tool(repo, *args)
    off, _ = run_tool(repo, *args, "--no-cache")
    got, want = json.loads(after.stdout), json.loads(off.stdout)
    assert find(got, "api.unknown_symbol") and normalise(got) == normalise(want)


# ---------------------------------------------------------------------------------------------- tampering (spec 5, 6)

def _set_mac(shard, mac):
    doc = json.load(open(shard, encoding="utf-8"))
    key = sorted(doc["entries"])[0]
    doc["entries"][key][1] = mac
    json.dump(doc, open(shard, "w", encoding="utf-8"))


def test_wrong_mac_entry_ignored_one_v_note(repo):
    commit_all(repo, many_clean_files(6))
    audit_json(repo)
    honest, p0 = audit_json(repo, "-v")
    shards = shard_files(cache_dir(repo))
    assert shards and p0.get("cache_hits", 0) > 0
    _set_mac(shards[0], "0" * 64)
    proc, prof = run_tool(repo, "audit", "--format", "json", "-v")
    res = json.loads(proc.stdout)
    notes = [ln for ln in proc.stderr.splitlines() if "result cache" in ln]
    assert len(notes) == 1, proc.stderr                                         # one note on stderr, not one per entry
    assert normalise(res) == normalise(honest) and "result cache" not in json.dumps(res["notes"])
    assert prof["cache_hits"] == p0["cache_hits"] - 1                           # exactly the forged entry was recomputed
    quiet, _ = run_tool(repo, "audit", "--format", "json")
    assert "result cache" not in quiet.stderr                                   # and only under -v


COMMANDS = {
    "audit": (["audit"], False),
    "check-all": (["check", "--all", "--cache"], False),
    "staged": (["check", "--cache"], True),
}


@pytest.mark.parametrize("name", sorted(COMMANDS))
@pytest.mark.parametrize("agent", AGENT_ENVS)
def test_agent_cached_pass_then_key_is_block(repo, tmp_path, name, agent):
    command, staged = COMMANDS[name]
    command = [*command, "--format", "json"]
    commit_all(repo, {"app/ok.py": CLEAN, "app/other.py": CLEAN})
    repo.write("app/ok.py", f'KEY = "{AWS}"\n')                      # the file now holds a provider key
    repo.add() if staged else repo.commit("add the key")
    forge(repo, *command)                                            # the user's key signs "clean" for the new blob
    person = run_tool(repo, *command)
    assert person[1].get("cache_hits", 0) > 0, person[0].stderr      # the forged entries are real, a person's run reads them
    before = snapshot(cache_dir(repo))
    proc, prof = run_tool(repo, *command, env=agent)
    res = json.loads(proc.stdout)
    assert res["verdict"] == "block" and find(res, "secrets.hardcoded") and prof.get("cache_hits", 0) == 0
    assert snapshot(cache_dir(repo)) == before
    own = str(tmp_path / "own-cache")                                # the agent's own directory and its own key
    forge(repo, *command, env={"AIGATE_CACHE_DIR": own})
    before_own = snapshot(own)
    proc, prof = run_tool(repo, *command, env={**agent, "AIGATE_CACHE_DIR": own})
    assert json.loads(proc.stdout)["verdict"] == "block" and prof.get("cache_hits", 0) == 0
    assert snapshot(own) == before_own


@pytest.mark.parametrize("env", AGENT_ENVS)
def test_agent_run_reads_and_writes_nothing(repo, env):
    commit_all(repo, {**many_clean_files(4), "app/__init__.py": "", "app/utils.py": "def parse_date(text):\n    return text\n"})
    root = cache_dir(repo)
    for command in (["audit"], ["check", "--all", "--cache"], ["check", "--cache"]):
        prof = run_tool(repo, *command, "--format", "json", env=env)[1]
        assert prof.get("cache_hits", 0) == 0 and not os.path.exists(root), command
    repo.write("app/h.py", "from app.utils import parse_date\n")
    repo.add()
    deep = ("check", "--deep", "--offline", "--format", "json")
    run_tool(repo, *deep, env=env)
    assert not os.path.exists(root)                                  # no signed results and no symbol index for an agent
    run_tool(repo, *deep)
    assert [n for n in os.listdir(root) if n.startswith("symbols-v")]            # a person's run keeps its index
    audit_json(repo)
    before = snapshot(root)
    for command in (["audit"], ["check", "--all", "--cache"], deep):
        run_tool(repo, *command, "--format", "json", env=env)
    assert snapshot(root) == before


def test_person_forged_entry_cannot_hide_provider_key(repo):
    commit_all(repo, {"app/ok.py": CLEAN, "app/keys.py": f'KEY = "{AWS}"\n'})
    forge(repo, "audit", "--format", "json")
    res, prof = audit_json(repo)
    assert prof.get("cache_hits", 0) > 0                                         # the forged entries are in use
    # every cached check of keys.py (the secrets pass included) was answered by a forged entry, and the key is still found
    assert "app/keys.py" not in prof.get("cache_miss_paths", []), prof
    assert res["verdict"] == "block" and find(res, "secrets.hardcoded")
    assert [f["path"] for f in find(res, "secrets.hardcoded")] == ["app/keys.py"]


# ---------------------------------------------------------------------------------------------- secrets at rest (spec 7)

def _every_cache_byte(repo):
    """The text of every file under the cache folder (shards, key, anything else), as latin-1 so nothing is lost."""
    out = []
    for base, _dirs, names in os.walk(cache_dir(repo)):
        for name in names:
            with open(os.path.join(base, name), "rb") as fh:
                out.append(fh.read().decode("latin-1"))
    return "\n".join(out)


def test_fixture_key_never_in_cache_files(repo):
    b64 = base64.b64encode(AWS.encode()).decode()
    commit_all(repo, {
        "app/a.py": f"x = eval(y)  # TODO rotate {AWS}\n",
        "app/b.py": f'password = "{PASSWORD}"\ny = eval(z)  # TODO {PASSWORD}\n',
        "app/c.py": f"# TODO: {AWS[::-1]}\nz = eval(w)\n",
        "app/e.py": f"v = eval(a)  # TODO {b64}\n",                                         # base64, padded
        "app/f.py": f"v = eval(a)  # TODO {base64.urlsafe_b64encode(AWS.encode()).decode().rstrip('=')}\n",   # URL-safe, bare
        "app/g.py": f"v = eval(a)  # TODO {AWS.encode().hex()} and {AWS.encode().hex().upper()}\n",           # hex
        "app/h.py": f"v = eval(a)  # TODO {AWS.lower()} {PASSWORD}\n",                     # lower case and a password
        "app/i.py": f"v = eval(a)  # TODO {AWS.lower()[::-1]} {base64.b64encode(PASSWORD.encode()).decode()}\n",
        "app/j.js": f"eval(x); // TODO {b64}\nconsole.log('{AWS.lower()}');\n",
        "app/d.py": CLEAN,
    })
    cold, _ = audit_json(repo)
    res, prof = audit_json(repo)
    assert find(res, "secrets.hardcoded") and find(res, "security.eval") and prof.get("cache_hits", 0) > 0
    assert len(find(res, "code.todo")) >= 8                          # the lines the cache must not keep are findings
    text = _every_cache_byte(repo)
    assert text
    for secret in (AWS, PASSWORD, base64.b64encode(PASSWORD.encode()).decode()):
        for form in secret_forms(secret):
            assert form not in text, form
    assert normalise(res) == normalise(cold) == normalise(audit_json(repo, "--no-cache")[0])


def test_no_line_of_source_text_is_stored(repo):
    commit_all(repo, {
        "app/q.py": "def f(x):\n    eval(x)  # TODO zebra-marmalade-quokka\n    y = md5(x)  # TODO ocelot-pamphlet-sorbet\n    return x\n",
        "web/q.js": "console.log('narwhal-biscuit-trellis');\nvar t = 1; // TODO gazelle-lantern-tundra\n",
        "tests/test_q.py": "def test_a():\n    assert 'walrus-cobble-meringue' == 'walrus-cobble-meringue'\n",
    })
    cold, _ = audit_json(repo, "--strict")
    warm, prof = audit_json(repo, "--strict")
    for rule in ("code.todo", "code.console_log"):
        assert find(warm, rule), rule
    assert prof.get("cache_hits", 0) > 0 and prof.get("cache_refused", 0) == 0
    text = _every_cache_byte(repo)
    assert text
    for word in ("zebra", "marmalade", "ocelot", "pamphlet", "narwhal", "biscuit", "gazelle", "lantern", "walrus", "cobble"):
        assert word not in text, word
    assert normalise(warm) == normalise(cold) == normalise(audit_json(repo, "--strict", "--no-cache")[0])
    edited = "def f(x):\n    eval(x)  # TODO zebra-marmalade-quokka\n    return x\n"
    repo.write("app/q.py", edited)
    repo.commit("edit")
    again, _ = audit_json(repo, "--strict")
    assert normalise(again) == normalise(audit_json(repo, "--strict", "--no-cache")[0])


SHORT_PASSWORD = "S3cr" + "#t!9"                                  # 8 characters with symbols, built at run time
PASSPHRASE = "correcthorse" + "batterystaple" + "xyz"              # 28 letters, built at run time


def _constant_fixture(secret, name_secret=None):
    """One file per place a constant can reach a finding: a shell call, an auth= call, eval, exec, pickle.loads on a bytes
    literal and (with `name_secret`) the name of a function."""
    files = {
        "app/shell1.py": f'import os\n\n\ndef go(dest):\n    os.system("sshpass -p {secret} rsync -a . " + dest)\n',
        "app/shell2.py": f'import subprocess\n\n\ndef go(d):\n    subprocess.run("echo {secret} | tee out" + d, shell=True)\n',
        "app/auth.py": f"import requests\n\n\ndef go(url):\n    return requests.get(url, auth=('admin', '{secret}'), verify=False)\n",
        "app/ev.py": f'def go(x):\n    return eval("{secret}" + x)\n',
        "app/ex.py": f'def go(x):\n    exec("{secret}" + x)\n',
        "app/pk.py": f'import pickle\n\n\ndef go(data):\n    return pickle.loads(b"{secret}" + data)\n',
    }
    if name_secret:
        files["app/named.py"] = f"import os\n\n\ndef run_{name_secret}(cmd):\n    os.system(cmd)\n"
    return files


@pytest.mark.parametrize("secret", [SHORT_PASSWORD, PASSPHRASE], ids=["short-password", "letters-passphrase"])
@pytest.mark.parametrize("command", [("audit", "--strict"), ("check", "--all", "--cache", "--strict")],
                         ids=["audit", "check-all"])
def test_constants_and_names_in_findings_never_reach_the_cache(repo, secret, command):
    files = _constant_fixture(secret, PASSPHRASE)
    commit_all(repo, files)
    args = (*command, "--format", "json")

    def run(*extra):
        proc, prof = run_tool(repo, *args, *extra)
        assert proc.returncode in (0, 1), proc.stderr
        return json.loads(proc.stdout), prof
    cold, _ = run()
    warm, prof = run()
    off, _ = run("--no-cache")
    assert normalise(cold) == normalise(warm) == normalise(off)
    paths = {f["path"] for f in warm["findings"] if not f["rule"].startswith("secrets.")}
    assert paths >= set(files), set(files) - paths                      # every file has a finding the cache could have kept
    assert not [f for f in warm["findings"] if f["rule"].startswith("secrets.") and f["path"] in files]
    text = _every_cache_byte(repo)
    assert text
    for word in (SHORT_PASSWORD, PASSPHRASE):
        for form in secret_forms(word):
            assert form not in text, form


def _quote_free_fixture(secret):
    """Constants written without a quote character: bytes([0x..]).decode(), chr() sums, hex, octal and underscore numbers.
    `ast.unparse` respells them (as decimal numbers), so they match nothing on the line."""
    raw = secret.encode()
    hexes = ", ".join(f"0x{b:02X}" for b in raw)
    chars = " + ".join(f"chr({b})" for b in raw)
    number = int.from_bytes(raw[:5], "big")                              # one big number, written four ways
    return {
        "app/q1.py": f"import os\n\n\ndef go():\n    os.system(bytes([{hexes}]).decode())\n",
        "app/q2.py": f"import pickle\n\n\ndef go():\n    return pickle.loads(bytes([{hexes}]))\n",
        "app/q3.py": f"def go():\n    exec({chars})\n",
        "app/q4.py": f"import requests\n\n\ndef go(url):\n    return requests.get(url, auth=({chars}, {number:#x}), verify=False)\n",
        "app/q5.py": f"import os\n\n\ndef go():\n    os.system(str({number:#x}) + str({number:#o}))\n",
        "app/q6.py": f"def go():\n    return eval(str({number:_}) + str({number:#b}))\n",
    }


def test_quote_free_constants_never_reach_the_cache_with_audit_opted_in(repo):
    secret = SHORT_PASSWORD + PASSPHRASE
    raw = secret.encode()
    number = int.from_bytes(raw[:5], "big")
    files = _quote_free_fixture(secret)
    commit_all(repo, files)                                              # the config says cache = "audit"
    cold, _ = audit_json(repo, "--strict")
    warm, prof = audit_json(repo, "--strict")
    off, _ = audit_json(repo, "--strict", "--no-cache")
    assert normalise(cold) == normalise(warm) == normalise(off)
    paths = {f["path"] for f in warm["findings"] if not f["rule"].startswith("secrets.")}
    assert paths >= set(files), set(files) - paths                      # every file has a finding the cache could have kept
    assert not [f for f in warm["findings"] if f["rule"].startswith("secrets.") and f["path"] in files]
    assert shard_files(cache_dir(repo))                                  # the cache is on: it holds the clean files
    text = _every_cache_byte(repo)
    spellings = {", ".join(str(b) for b in raw), ",".join(str(b) for b in raw), " + ".join(f"chr({b})" for b in raw),
                 ", ".join(f"0x{b:02X}" for b in raw), ", ".join(f"0x{b:02x}" for b in raw)}
    spellings |= {str(number), f"{number:#x}", f"{number:#o}", f"{number:#b}", f"{number:_}", f"{number:x}"}
    spellings |= {", ".join(str(b) for b in raw[i:i + 6]) for i in range(0, len(raw) - 5, 3)}      # pieces of the byte list
    for word in (secret, SHORT_PASSWORD, PASSPHRASE):
        spellings |= secret_forms(word)
    for form in sorted(spellings):
        assert form not in text, form


def test_a_file_with_findings_and_no_constants_is_rechecked_too(repo):
    # was: findings without constants are cached and replayed. No finding is stored, constants or not.
    commit_all(repo, {"app/m.py": "import os\n\n\ndef go(cmd, data):\n    os.system(cmd)\n    return eval(data)\n", "app/d.py": CLEAN})
    cold, _ = audit_json(repo, "--strict")
    warm, prof = audit_json(repo, "--strict")
    assert find(warm, "security.shell") and find(warm, "security.eval")
    assert prof.get("cache_miss_paths") == ["app/m.py"] and prof.get("cache_hits", 0) > 0, prof      # rechecked; d.py is a hit
    assert normalise(cold) == normalise(warm)


def test_constants_in_findings_are_not_stored(repo):
    # a security finding's key carries the code of the call (ast.unparse), not the text of the line: a constant in it is
    # source text too
    secret_like = AWS.lower()
    commit_all(repo, {
        "app/s.py": "\n".join(["def f(q, cur):",
                               f"    eval('{secret_like}' + q)",
                               f"    eval('{base64.b64encode(AWS.encode()).decode()}' + q)",
                               f"    eval('{AWS.encode().hex()}' + q)",
                               f"    eval('{AWS[::-1]}' + q)",
                               f"    cur.execute('select 1 where a = ' + q + ' and p = {PASSWORD}')", ""]),
        "app/d.py": CLEAN,
    })
    cold, _ = audit_json(repo)
    off, _ = audit_json(repo, "--no-cache")
    warm, prof = audit_json(repo)
    assert find(warm, "security.eval") and find(warm, "security.sql_injection") and not find(warm, "secrets.generic")
    text = _every_cache_byte(repo)
    assert len(find(warm, "security.eval")) == 4 and not find(warm, "secrets.hardcoded")      # the file is cached, not skipped
    for secret in (AWS, PASSWORD):
        for form in secret_forms(secret):
            assert form not in text, form
    assert normalise(cold) == normalise(warm) == normalise(off)


def test_files_with_findings_are_rechecked_and_never_stored_even_in_an_audit(repo):
    # was: findings are stored and replayed in an audit. No finding is stored in any mode now: the file is checked every time.
    commit_all(repo, {"app/q.py": "def f(x):\n    eval(x)  # TODO later\n    return x\n", "app/d.py": CLEAN})
    cold, _ = audit_json(repo)
    warm, prof = audit_json(repo)
    assert find(warm, "security.eval") and find(warm, "code.todo")
    assert prof.get("cache_miss_paths") == ["app/q.py"] and prof.get("cache_hits", 0) > 0      # q.py is rechecked, d.py is not
    assert normalise(warm) == normalise(cold) == normalise(audit_json(repo, "--no-cache")[0])
    for shard in shard_files(cache_dir(repo)):
        for entry in json.load(open(shard, encoding="utf-8"))["entries"].values():
            assert entry[2][0] == []                                           # every stored verdict is "nothing found"


def test_the_default_is_off_for_an_audit_too(repo):
    commit_all(repo, many_clean_files(4), opt_in=False)
    res, prof = twice(repo, "audit", "--format", "json")
    assert prof.get("cache_hits", 0) == 0 and not os.path.exists(cache_dir(repo))
    commit_all(repo, {".aigate/lite.toml": '[gate]\ncache = "audit"\n'}, "opt in")
    assert twice(repo, "audit", "--format", "json")[1].get("cache_hits", 0) > 0


# ---------------------------------------------------------------------------------------------- size and no-cache (spec 8, 9)

def test_over_cap_evicts_oldest_results_correct(repo):
    files = {**many_clean_files(30), **class_a_fixture(), ".aigate/lite.toml": '[gate]\ncache = "audit"\ncache_max_mb = 0.02\n'}
    commit_all(repo, files)
    audit_json(repo)
    audit_json(repo)
    size = sum(os.path.getsize(p) for p in shard_files(cache_dir(repo)))
    assert 0 < size <= int(0.02 * 1024 * 1024)
    res, prof = audit_json(repo)
    off, _ = audit_json(repo, "--no-cache")
    assert normalise(res) == normalise(off) and prof.get("cache_hits", 0) > 0


def test_no_cache_reads_and_writes_nothing(repo):
    commit_all(repo, many_clean_files(6))
    root = cache_dir(repo)
    for command in (["audit"], ["check", "--all"], ["check", "--all", "--cache"]):
        prof = run_tool(repo, *command, "--no-cache", "--format", "json")[1]
        assert prof.get("cache_hits", 0) == 0 and not os.path.exists(root), command
    audit_json(repo)
    before = snapshot(root)
    _, prof = audit_json(repo, "--no-cache")
    assert prof.get("cache_hits", 0) == 0 and snapshot(root) == before
    run_tool(repo, "review", "--no-cache", "--offline", "--format", "json")
    assert snapshot(root) == before


# ---------------------------------------------------------------------------------------------- notes and time (equivalence)

NOTE_FILES = {"web/open.js": "const a = 1; /* never closed\nconst b = 2;\n", "web/tpl.ts": "const s = `a ${ b ;\nconst t = 1;\n",
              "app/ok.py": CLEAN}


@pytest.mark.parametrize("command", [["audit"], ["check", "--all", "--cache"]], ids=["audit", "check-all"])
def test_lang_fallback_notes_identical_warm(repo, command):
    commit_all(repo, NOTE_FILES)
    args = [*command, "--format", "json", "-v"]

    def notes(*extra):
        proc, prof = run_tool(repo, *args, *extra)
        return json.loads(proc.stdout), prof
    off, _ = notes("--no-cache")
    assert [n for n in off["notes"] if n.startswith("lang.fallback")]            # the fixture really makes the lexer give up
    cold, p1 = notes()
    warm, p2 = notes()
    assert p2.get("cache_hits", 0) > 0
    assert normalise(cold) == normalise(warm) == normalise(off)


LONG_JS = "export function big(x) {\n" + "".join(f"  x += {i};\n" for i in range(400)) + "  return x;\n}\n"


@pytest.mark.parametrize("command", [["audit", "--strict"], ["check", "--all", "--strict", "--cache"]], ids=["audit", "check-all"])
def test_lex_timeout_never_stored(repo, command):
    commit_all(repo, {"web/big.js": LONG_JS, "web/big.test.js": LONG_JS.replace("big", "bigTest"), **many_clean_files(4)})
    driver = ("import sys\n"
              f"sys.path.insert(0, {str(SCRIPT.parent)!r})\n"
              "import aigate_lite as a\n"
              "a.LEX_SECONDS = -1.0\n"                                           # every lexer and structure pass is out of time
              "sys.exit(a.main(sys.argv[1:]))\n")
    slow = subprocess.run([sys.executable, "-c", driver, *command, "--format", "json", "-v"], cwd=repo.path,
                          env={**clean_env(repo)}, capture_output=True, text=True)
    assert slow.returncode in (0, 1), slow.stderr
    assert [n for n in json.loads(slow.stdout)["notes"] if "lang.fallback" in n]  # the run did give up on the files
    res, prof = (lambda p: (json.loads(p[0].stdout), p[1]))(run_tool(repo, *command, "--format", "json"))
    off = json.loads(run_tool(repo, *command, "--format", "json", "--no-cache")[0].stdout)
    assert [f for f in find(res, "size.function_length") if f["path"] == "web/big.js"]     # not the slow run's empty verdict
    assert normalise(res) == normalise(off) and prof.get("cache_hits", 0) > 0


def test_removed_keys_old_version_cache_equivalence(repo):
    commit_all(repo, {".aigate/lite.toml": "[gate]\ncache = true\n",
                      "m.py": "def g(x):\n    a = 1\n    b = eval(x)\n    return a + b\n"})
    proc = repo.run("baseline")
    assert proc.returncode == 0, proc.stderr
    repo.commit("baseline")
    repo.write("m.py", "def g(x):\n    a = eval(x)\n    b = eval(x)\n    return a + b\n")   # a new copy of the baselined pattern
    repo.add()
    off = json.loads(run_tool(repo, "check", "--format", "json", "--no-cache")[0].stdout)
    cold = json.loads(run_tool(repo, "check", "--format", "json")[0].stdout)
    warm, prof = run_tool(repo, "check", "--format", "json")
    warm = json.loads(warm.stdout)
    assert normalise(off) == normalise(cold) == normalise(warm) and prof.get("cache_hits", 0) > 0
    new = [f for f in off["findings"] if f["rule"] == "security.eval" and f["line"] == 2]
    assert new and new[0]["allowed"] is None                    # the removed line carried no eval: the copy is not accepted


# ---------------------------------------------------------------------------------------------- configuration and enabling

def twice(repo, *args, env=None):
    out = None
    for _ in range(2):
        proc, prof = run_tool(repo, *args, env=env)
        assert proc.returncode in (0, 1), proc.stderr
        out = (json.loads(proc.stdout) if "json" in args else proc.stdout), prof
    return out


def test_config_audit_value(repo):
    commit_all(repo, {**many_clean_files(4), ".aigate/lite.toml": '[gate]\ncache = "audit"\n'})
    res, prof = twice(repo, "audit", "--format", "json")
    assert not find(res, "gate.config_invalid") and prof.get("cache_hits", 0) > 0
    repo.write("app/new.py", CLEAN)
    repo.add()
    _, staged = twice(repo, "check", "--format", "json")
    assert staged.get("cache_hits", 0) == 0                                        # "audit" means audit, not the commit hook


def test_invalid_cache_value_message(repo):
    commit_all(repo, {**many_clean_files(4), ".aigate/lite.toml": '[gate]\ncache = "yes"\n'})
    res, prof = twice(repo, "audit", "--format", "json")
    assert [f["message"] for f in find(res, "gate.config_invalid")] == ['gate.cache must be true, false or "audit"']
    assert prof.get("cache_hits", 0) == 0 and not os.path.exists(cache_dir(repo))


@pytest.mark.parametrize("value", ["0", "-5", '"big"', "1e9", "true"])
def test_invalid_cache_max_mb_is_reported_and_falls_back_to_50(repo, value):
    commit_all(repo, {**many_clean_files(4), ".aigate/lite.toml": f'[gate]\ncache = "audit"\ncache_max_mb = {value}\n'})
    res, prof = twice(repo, "audit", "--format", "json")
    problems = [f["message"] for f in find(res, "gate.config_invalid")]
    assert len(problems) == 1 and "gate.cache_max_mb" in problems[0]
    assert prof.get("cache_hits", 0) > 0                                         # the cache still works, with the default cap


def test_cache_true_enables_check(repo):
    commit_all(repo, {".aigate/lite.toml": "[gate]\ncache = true\n"})
    repo.write("app/new.py", CLEAN)
    repo.add()
    res, prof = twice(repo, "check", "--format", "json")
    assert prof.get("cache_hits", 0) > 0 and not find(res, "gate.config_invalid")


@pytest.mark.parametrize("var", ["CI", "GITHUB_ACTIONS"])
def test_ci_env_audit_default_off(repo, var):
    commit_all(repo, many_clean_files(4))
    assert twice(repo, "audit", "--format", "json")[1].get("cache_hits", 0) > 0          # outside CI the same audit hits
    shutil.rmtree(cache_dir(repo))
    _, prof = twice(repo, "audit", "--format", "json", env={var: "true"})
    assert prof.get("cache_hits", 0) == 0 and not os.path.exists(cache_dir(repo))
    assert twice(repo, "check", "--all", "--cache", "--format", "json", env={var: "true"})[1].get("cache_hits", 0) > 0
    shutil.rmtree(cache_dir(repo))
    repo.write(".aigate/lite.toml", "[gate]\ncache = true\n")
    repo.commit("cache = true")
    assert twice(repo, "audit", "--format", "json", env={var: "true"})[1].get("cache_hits", 0) > 0


def test_cache_dir_inside_repo_off(repo):
    commit_all(repo, many_clean_files(4))
    inside = str(repo.path / ".cache-here")
    proc, prof = run_tool(repo, "audit", "--format", "json", "-v", env={"AIGATE_CACHE_DIR": inside})
    assert prof.get("cache_hits", 0) == 0 and not os.path.exists(inside)
    assert "inside the repository" in proc.stderr
    assert "inside the repository" not in json.dumps(json.loads(proc.stdout)["notes"])


def test_doctor_entries_and_size(repo):
    commit_all(repo, many_clean_files(6))
    audit_json(repo)

    def cache_line(*env):
        proc = repo.run("doctor", "--offline", "--format", "json", env=clean_env(repo, **dict(env)))
        return [c for c in json.loads(proc.stdout) if c["id"] == "cache"][0]
    got = cache_line()
    m = re.fullmatch(r"result cache on for audit; (\d+) entries, ([\d.]+) MB; (.+)", got["detail"])
    assert m and int(m.group(1)) > 0 and m.group(3) == cache_dir(repo), got
    assert "off in CI" in cache_line(("CI", "true"))["detail"]
    repo.write(".aigate/lite.toml", "[gate]\ncache = false\n")
    assert 'result cache off (enable: [gate] cache = "audit"' in cache_line()["detail"]       # how to turn it on, in the message
    repo.write(".aigate/lite.toml", "[gate]\ncache = true\n")
    assert "on for audit and check" in cache_line()["detail"]
    repo.write(".aigate/lite.toml", "")
    assert "inside the repository" in cache_line(("AIGATE_CACHE_DIR", str(repo.path / "c")))["detail"]


# ---------------------------------------------------------------------------------------------- concurrency and damage

def test_concurrent_audits_equal_and_cache_readable(repo):
    commit_all(repo, {**many_clean_files(30), **class_a_fixture()})
    off, _ = audit_json(repo, "--no-cache")
    env = {**clean_env(repo)}
    procs = [subprocess.Popen([sys.executable, str(SCRIPT), "audit", "--format", "json"], cwd=repo.path, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
    outs = [p.communicate() for p in procs]
    for p, (out, err) in zip(procs, outs):
        assert p.returncode in (0, 1), err
        assert normalise(json.loads(out)) == normalise(off)
    again, prof = audit_json(repo)
    assert normalise(again) == normalise(off) and prof.get("cache_hits", 0) > 0
    assert not [n for n in os.listdir(os.path.join(cache_dir(repo), "results-v3")) if n.endswith(".tmp")]


def test_corrupt_shard_is_a_miss(repo):
    commit_all(repo, {**many_clean_files(20)})
    audit_json(repo)
    _, warm = audit_json(repo)
    shards = shard_files(cache_dir(repo))
    assert len(shards) > 3
    with open(shards[0], "w", encoding="utf-8") as fh:
        fh.write("{not json")
    with open(shards[1], "w", encoding="utf-8") as fh:
        fh.write("[" * 200000)
    with open(shards[2], "wb") as fh:
        fh.write(b"\xff\xfe\x00")
    res, prof = audit_json(repo)
    off, _ = audit_json(repo, "--no-cache")
    assert normalise(res) == normalise(off) and not find(res, "gate.error")
    assert 0 < prof["cache_hits"] < warm["cache_hits"]


def test_corrupt_shard_is_counted_once_in_the_note(repo):
    commit_all(repo, many_clean_files(8))
    audit_json(repo)
    with open(shard_files(cache_dir(repo))[0], "w", encoding="utf-8") as fh:
        fh.write("{not json")
    proc, _ = run_tool(repo, "audit", "--format", "json", "-v")
    notes = [ln for ln in proc.stderr.splitlines() if "result cache" in ln]
    assert len(notes) == 1 and "1 unreadable file ignored" in notes[0], notes          # read twice (lookup, save), counted once
    again, _ = run_tool(repo, "audit", "--format", "json", "-v")
    assert "result cache" not in again.stderr                                         # the run replaced the damaged shard


def test_a_shard_is_never_written_larger_than_it_is_read(tmp_path):
    cache = aigate.ResultCache(str(tmp_path / "cache"), max_mb=1000)                  # 1000 MB / 64 is over the 4 MB read limit
    for n in range(60):
        key = "ab" + f"{n:062x}"
        cache.store(key, [], ["x" * 100_000], "a.py")
    cache.save()
    path = os.path.join(str(tmp_path / "cache"), "results-v3", "ab.json")
    assert 0 < os.path.getsize(path) <= aigate.ResultCache.MAX_SHARD_BYTES
    fresh = aigate.ResultCache(str(tmp_path / "cache"), max_mb=1000)
    assert fresh.lookup("ab" + f"{59:062x}") is not None and fresh.bad_shards == 0     # the newest entries are what stays


# ---------------------------------------------------------------------------------------------- no agent, no cache files

def test_agent_found_only_in_a_commit_trailer_creates_no_cache_files(repo):
    commit_all(repo, {"app/a.py": CLEAN})
    repo.write("app/b.py", "x = 1\n")
    repo.commit("feat: b\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
    root = cache_dir(repo)
    assert not os.path.exists(root)
    proc, prof = run_tool(repo, "check", "--range", "HEAD~1..HEAD", "--cache", "--format", "json")
    assert json.loads(proc.stdout)["provenance"]["kind"] == "agent" and prof.get("cache_hits", 0) == 0
    assert not os.path.exists(root), os.listdir(root)                      # neither the folder nor results.key
    run_tool(repo, "check", "--range", "HEAD~1..HEAD", "--cache", "--format", "json")
    assert not os.path.exists(root)


def test_a_person_range_still_uses_the_cache(repo):
    commit_all(repo, {"app/a.py": CLEAN})
    repo.write("app/b.py", "x = 1\n")
    repo.commit("feat: b")
    run_tool(repo, "check", "--range", "HEAD~1..HEAD", "--cache", "--format", "json")
    assert shard_files(cache_dir(repo)) and os.path.exists(os.path.join(cache_dir(repo), "results.key"))


def test_doctor_creates_no_cache_files(repo):
    root = cache_dir(repo)

    def doctor():
        proc = repo.run("doctor", "--offline", "--format", "json", env=clean_env(repo))
        assert proc.returncode in (0, 1), proc.stderr
        return [c for c in json.loads(proc.stdout) if c["id"] == "cache"][0]
    assert not os.path.exists(root)
    got = doctor()
    assert not os.path.exists(root) and got["status"] == "ok" and "0 entries" in got["detail"], got      # not even the folder
    os.makedirs(root)
    doctor()
    assert os.listdir(root) == []                                                   # no results.key, no probe file left
    commit_all(repo, many_clean_files(4))
    audit_json(repo)
    before = snapshot(root)
    assert "entries" in doctor()["detail"] and snapshot(root) == before


# ---------------------------------------------------------------------------------------------- the rule table and the payload

CLASS_A = ["secrets.hardcoded", "secrets.generic", "suppress.security", "suppress.blanket", "suppress.type", "suppress.coverage",
           "suppress.lint", "suppress.type_cast", "code.console_log", "code.todo", "code.placeholder", "code.stub",
           "code.swallowed_exception", "code.generate_directive", "code.mutable_default", "code.bare_except",
           "code.debug_leftover", "code.unused_import", "code.syntax_error", "security.eval", "security.shell",
           "security.deserialization", "security.sql_injection", "security.verification_disabled",
           "security.insecure_default", "security.weak_crypto", "security.xss", "perf.nested_loops",
           "perf.quadratic_pattern", "perf.call_in_loop", "perf.exponential_recursion", "size.function_length",
           "size.complexity", "ci.unpinned_action", "ci.pr_target_checkout", "ci.check_disabled", "ci.secret_echo",
           "ci.permissions_widened", "shell.pipe_to_shell", "docker.latest_tag", "docker.secret_in_layer"]
CLASSES = {"file", "file-uncached", "change", "cross-file", "run", "network", "git", "review", "commands"}


def test_every_rule_classified():
    table = aigate.RULE_CACHE_CLASS
    assert set(table) == set(aigate.RULES) and set(table.values()) <= CLASSES
    assert sorted(r for r, c in table.items() if c == "file") == sorted(CLASS_A) and len(CLASS_A) == 41
    assert {r for r, c in table.items() if c == "network"} == {r for r in aigate.RULES if r.startswith("deps.")}
    assert {r for r, c in table.items() if c == "review"} >= {"api.unknown_symbol", "api.bad_call", "api.broken_caller"}


def test_fixture_makes_every_per_file_rule_fire_and_nothing_is_refused(repo):
    commit_all(repo, class_a_fixture())
    agent = json.loads(run_tool(repo, "audit", "--format", "json", "--no-cache", env={"AIGATE_PROVENANCE": "agent"})[0].stdout)
    assert set(CLASS_A) <= {f["rule"] for f in agent["findings"]}
    audit_json(repo, "--strict")
    res, prof = audit_json(repo, "--strict")
    assert prof.get("cache_hits", 0) > 0 and prof.get("cache_refused", 0) == 0
    assert normalise(res) == normalise(audit_json(repo, "--strict", "--no-cache")[0])


def test_store_refuses_every_finding_and_keeps_clean_verdicts(tmp_path):
    cache = aigate.ResultCache(str(tmp_path / "cache"))
    assert cache.enabled
    key = "ab" * 32
    before = aigate.PROFILE["cache_refused"]
    for finding in (aigate.make("deps.vulnerable", "a.py", 1, "known vulnerability", key="x"),      # not a per-file rule
                    aigate.make("code.todo", "other.py", 1, "todo", key="x"),                      # another path
                    aigate.make("code.todo", "a.py", 1, "todo", key="x")):                         # a per-file finding of a.py
        assert cache.store(key, [finding], [], "a.py") is False
        assert cache.lookup(key) is None
    assert aigate.PROFILE["cache_refused"] == before + 3
    assert cache.store(key, [], [], "a.py") and cache.lookup(key) == ([], [])


def test_an_entry_that_holds_a_finding_is_never_used(tmp_path):
    # was: the stored finding fields round-trip. Findings are not stored; a signed entry that carries one is ignored.
    cache = aigate.ResultCache(str(tmp_path / "cache"))
    key = "cd" * 32
    finding = ["code.todo", 7, "msg", "warn", "k", None, None, None, False]
    payload = [[finding], []]
    cache._shard(key[:2])[key] = [time.time(), aigate._hmac(cache.secret, aigate._entry_bytes(key, payload)), payload]
    assert cache.lookup(key) is None and cache.bad == 1
    assert cache.store(key, [], ["lang.fallback: a.py: unterminated comment; line-based checks used"], "a.py")
    assert cache.lookup(key)[0] == []
