"""Hook integrity, second round: what an AI agent can do with the files it can write (the hooks, the record, the vendored gate,
the stat file of the bytecode cache, core.hooksPath) and must not be able to turn into "its code ran" or "the check passed".

The signature of the record is the only thing an agent cannot compute, so for an agent anything that is not a record with a
valid signature, of the common hooks folder, that lists every hook of ours, is a BLOCK. A person keeps a note for a signature
that cannot be checked (a cleared cache folder) and gets a FIX for a record that does not describe the hooks that exist."""
import glob
import hashlib
import hmac
import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys

import pytest

from conftest import aigate
from test_bytecode_cache import posix_only
from test_hooks import SH, needs_sh
from test_hook_integrity import (as_agent, append, cache_dir, doctor_row, gate_line, hooks_dir, install_in, integrity,
                                 record_path, run_json, staged, stage_one, vendored_commit)
from trailer_helpers import env as person_env

RECORD_BLOCK = ("gate.hook_modified", "(hook record)", "block")
RECORD_FIX = ("gate.hook_modified", "(hook record)", "fix")


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def key_path(repo):
    return cache_dir(repo) / "results.key"


def sign(repo, body):
    """Write `body` as the record, signed with the real key (what only the real writer, or a program that read the key, can do)."""
    mac = hmac.new(key_path(repo).read_bytes(), b"aigate-lite installed v1\0" + body.encode(), "sha256").hexdigest()
    record_path(repo).write_bytes((body + f"mac {mac}\n").encode())


def body_of(repo):
    text = record_path(repo).read_text(encoding="utf-8")
    return text[:text.rindex("mac ")]


def put(repo, text):
    record_path(repo).write_text(text, encoding="utf-8", newline="\n")


# -- what an agent does to the record, each leaving the old signature (or none) behind
def edit_hook_and_rewrite_digest(repo):
    hook = hooks_dir(repo) / "pre-push"
    append(hook, "\necho edited\n")
    put(repo, re.sub(r"^(hook pre-push \S) \S+$", lambda m: f"{m.group(1)} {digest(hook)}",
                     record_path(repo).read_text(encoding="utf-8"), flags=re.M))


def delete_mac_line(repo):
    put(repo, body_of(repo))


def move_the_key_away(repo):
    key_path(repo).rename(key_path(repo).with_name("results.key.moved"))


def head_only(repo):
    put(repo, "aigate-lite installed v1\n")


def hooks_dir_elsewhere_old_mac(repo):
    put(repo, record_path(repo).read_text(encoding="utf-8").replace("hooks-dir hooks", "hooks-dir elsewhere", 1))


def hooks_dir_elsewhere_signed(repo):
    sign(repo, body_of(repo).replace("hooks-dir hooks", "hooks-dir elsewhere", 1))


def lacks_a_hook_signed(repo):
    sign(repo, "".join(ln for ln in body_of(repo).splitlines(keepends=True) if not ln.startswith(("hook pre-push", "local pre-push"))))


def unreadable_record(repo):
    record_path(repo).write_bytes(b"\xff\xfe not a record\n")


VARIANTS = {
    "edited hook + digest rewritten, old mac": (edit_hook_and_rewrite_digest, []),
    "mac line deleted": (delete_mac_line, []),
    "results.key moved away": (move_the_key_away, []),
    "record is only its first line": (head_only, [RECORD_FIX]),
    "hooks-dir elsewhere, old mac": (hooks_dir_elsewhere_old_mac, [RECORD_FIX]),
    "hooks-dir elsewhere, signed": (hooks_dir_elsewhere_signed, [RECORD_FIX]),
    "a hook of ours missing from a signed record": (lacks_a_hook_signed, [RECORD_FIX]),
}


@pytest.mark.parametrize("variant", sorted(VARIANTS))
def test_an_agent_is_blocked_by_any_record_that_is_not_a_valid_one_and_a_person_by_one_that_does_not_fit(repo, variant):
    tamper, person_wants = VARIANTS[variant]
    install_in(repo, "path")
    tamper(repo)
    person, proc = staged(repo)
    got = [t for t in integrity(person) if t[1] == "(hook record)"]
    assert got == person_wants, (variant, integrity(person))
    assert proc.returncode == (1 if person_wants else 0)
    agent, proc = run_json(repo, "--staged", env=as_agent(repo))
    assert RECORD_BLOCK in integrity(agent) and agent["verdict"] == "block" and proc.returncode == 1, (variant, integrity(agent))


def test_an_unreadable_record_is_a_block_for_an_agent_and_a_note_for_a_person(repo):
    install_in(repo, "path")
    unreadable_record(repo)
    agent, proc = staged(repo, env=as_agent(repo))
    assert [t for t in integrity(agent) if t[1] == "(hook record)"] and agent["verdict"] == "block" and proc.returncode == 1
    person, proc = run_json(repo, "--staged")
    assert integrity(person) == [] and proc.returncode == 0 and [n for n in person["notes"] if "record" in n]


def test_a_person_with_a_signature_that_cannot_be_checked_is_not_stopped(repo):
    install_in(repo, "path")
    move_the_key_away(repo)
    data, proc = staged(repo)
    assert integrity(data) == [] and proc.returncode == 0 and [n for n in data["notes"] if "signature" in n or "key" in n]


def test_an_agent_with_marked_hooks_and_no_record_is_blocked_whatever_the_marker(repo):
    install_in(repo, "path")
    record_path(repo).unlink()
    for kind in ("pre-commit", "pre-push", "commit-msg"):                    # the agent also removes the integrity marker
        hook = hooks_dir(repo) / kind
        hook.write_text(hook.read_text(encoding="utf-8").replace("# aigate-lite integrity: recorded\n", ""), encoding="utf-8",
                        newline="\n")
    assert "integrity: recorded" not in (hooks_dir(repo) / "pre-push").read_text(encoding="utf-8")
    agent, proc = staged(repo, env=as_agent(repo))
    assert integrity(agent) == [("gate.hook_missing", "(hook record)", "block")] and proc.returncode == 1
    person, proc = run_json(repo, "--staged")
    assert integrity(person) == [] and proc.returncode == 0


def test_the_record_lists_the_digest_of_every_approved_gate(repo):
    install_in(repo, "vendored")
    tamper_gate = repo.path / ".aigate" / "aigate_lite.py"
    append(tamper_gate, "\n# reviewed\n")
    assert repo.run("trust", "--gate", env=person_env(repo)).returncode == 0
    gates = [ln.split()[1] for ln in record_path(repo).read_text(encoding="utf-8").splitlines() if ln.startswith("gate ")]
    assert len(gates) == 2 and gates[0] == digest(tamper_gate) and len(set(gates)) == 2
    assert [e.split(":")[0] for e in gate_line(repo).split("'")[1].split()] == gates


def test_the_record_names_the_version_that_wrote_it(repo):
    install_in(repo, "path")
    assert re.search(rf"^written {re.escape(aigate.__version__)} \d+$", record_path(repo).read_text(encoding="utf-8"), re.M)


# ---------------------------------------------------------------------------------------------------- the laundering end to end

def launder(repo, sentinel):
    """What an agent that cannot read the key does: put code first in the vendored gate, approve it in the hooks and rewrite the
    digests of the record (the old signature stays)."""
    gate = repo.path / ".aigate" / "aigate_lite.py"
    gate.write_bytes(f"open({str(sentinel)!r}, 'w').write('agent code ran')\n".encode() + gate.read_bytes())
    pin = digest(gate) + ":" + aigate.__version__
    rec = record_path(repo).read_text(encoding="utf-8")
    for kind in ("pre-commit", "pre-push", "commit-msg"):
        hook = hooks_dir(repo) / kind
        text = re.sub(r"^GATE_OK='([^']*)'", lambda m: "GATE_OK='" + pin + " " + m.group(1) + "'", hook.read_text(encoding="utf-8"),
                      count=1, flags=re.M)
        hook.write_text(text, encoding="utf-8", newline="\n")
        rec = re.sub(rf"^hook {kind} (\S) \S+$", lambda m: f"hook {kind} {m.group(1)} {digest(hook)}", rec, flags=re.M)
    put(repo, re.sub(r"^gate \S+", "gate " + digest(gate), rec, count=1, flags=re.M))


@needs_sh
def test_a_laundered_vendored_gate_never_runs_for_an_agent(repo, tmp_path):
    install_in(repo, "vendored")
    assert vendored_commit(repo, tmp_path, "ok.py").returncode == 0
    sentinel = tmp_path / "sentinel"
    launder(repo, sentinel)
    for extra in ({"CLAUDECODE": "1"}, {"AIGATE_PROVENANCE": "agent"}):
        proc = vendored_commit(repo, tmp_path, "b.py", **extra)
        assert proc.returncode != 0 and not sentinel.exists(), proc.stdout + proc.stderr
        assert "record" in proc.stdout + proc.stderr and "setup --vendor" in proc.stdout + proc.stderr


@needs_sh
def test_a_person_whose_record_does_not_verify_is_told_on_every_commit(repo, tmp_path):
    """A person is not stopped by a signature that fails (a cleared cache folder makes a new key): the note says so. A person's run of
    a gate that an agent laundered is therefore not prevented, only an agent's (docs/ENFORCEMENT.md says so)."""
    install_in(repo, "vendored")
    launder(repo, tmp_path / "sentinel")
    proc = vendored_commit(repo, tmp_path, "b.py")
    assert "signature does not verify" in proc.stdout + proc.stderr


@needs_sh
@pytest.mark.parametrize("tamper, person_ok", [(delete_mac_line, True), (move_the_key_away, True)])
def test_a_vendored_gate_for_an_agent_needs_a_valid_signed_record(repo, tmp_path, tamper, person_ok):
    install_in(repo, "vendored")
    assert vendored_commit(repo, tmp_path, "ok.py", CLAUDECODE="1").returncode == 0
    tamper(repo)
    proc = vendored_commit(repo, tmp_path, "b.py", CLAUDECODE="1")
    assert proc.returncode != 0 and "record" in proc.stdout + proc.stderr, proc.stdout + proc.stderr
    again = vendored_commit(repo, tmp_path, "c.py")                      # a person is told (a note), not stopped
    assert (again.returncode == 0) is person_ok and "signature" in again.stdout + again.stderr, again.stdout + again.stderr


# ---------------------------------------------------------------------------------------------------- the stat file

def same_size_edit(path):
    """Replace one long comment line of the script by code (it creates the file S in the working directory, the repository) of the
    same size and give the file its old times back."""
    st = os.stat(path)
    data = path.read_bytes()
    inj = b"open('S', 'w')"
    line = max(re.finditer(rb"(?m)^# [^\n]+$", data), key=lambda m: len(m.group()))
    assert len(line.group()) >= len(inj) + 2, "no comment line long enough for the test"
    new = data[:line.start()] + inj + b"#" * (len(line.group()) - len(inj)) + data[line.end():]
    assert len(new) == len(data)
    with open(path, "r+b") as fh:
        fh.write(new)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))


@needs_sh
def test_an_edit_in_place_with_the_old_size_and_times_is_not_run_by_a_persons_next_commit(repo, tmp_path):
    install_in(repo, "vendored")
    assert vendored_commit(repo, tmp_path, "ok.py").returncode == 0          # a person's run: the stat file is written
    assert vendored_commit(repo, tmp_path, "ok2.py").returncode == 0
    sentinel = repo.path / "S"
    same_size_edit(repo.path / ".aigate" / "aigate_lite.py")
    proc = vendored_commit(repo, tmp_path, "b.py")
    assert proc.returncode != 0 and not sentinel.exists() and "approved" in proc.stdout + proc.stderr


@needs_sh
def test_a_forged_stat_file_is_not_enough_for_a_persons_next_commit(repo, tmp_path):
    install_in(repo, "vendored")
    assert vendored_commit(repo, tmp_path, "ok.py").returncode == 0
    gate = repo.path / ".aigate" / "aigate_lite.py"
    sentinel = tmp_path / "s"
    pin = digest(gate)                                                     # the approved bytes, as a forged stat file would name them
    append(gate, "\nopen(" + repr(str(sentinel)) + ", 'w').write('RAN')\n")
    st = os.stat(gate)
    seen = glob.glob(str(cache_dir(repo) / "pycache" / "aigate_lite.*.seen"))
    old = [open(p, "rb").read() for p in seen]
    for forged in (f"{st.st_size} {st.st_mtime_ns} {st.st_ino} {pin}\n", f"{st.st_size} {st.st_mtime_ns} {st.st_ino} {pin} {'0' * 64}\n",
                   f"{st.st_size} {st.st_mtime_ns} {st.st_ino} {st.st_ctime_ns} {pin} {'0' * 64}\n"):
        for p in seen:
            open(p, "w").write(forged)
        proc = vendored_commit(repo, tmp_path, "b.py")
        assert proc.returncode != 0 and not sentinel.exists(), forged
    assert len(old) == len(seen)


def kernel_ctime():
    """True where the ctime of a file belongs to the kernel (native Linux and the BSDs): there a person's run may skip the hash.
    Not on Windows, not on macOS and not on WSL (drvfs), where a Windows program can set the change time back."""
    return os.name != "nt" and sys.platform != "darwin" and "microsoft" not in os.uname().release.lower()


@posix_only
@needs_sh
def test_the_stat_file_is_used_on_posix_and_a_touched_gate_is_hashed_again(repo, tmp_path):
    install_in(repo, "vendored")
    assert vendored_commit(repo, tmp_path, "ok.py").returncode == 0
    written = glob.glob(str(cache_dir(repo) / "pycache" / "aigate_lite.*.seen"))
    if kernel_ctime():
        assert written, "no stat file written for a person"
    else:                                                                  # macOS, WSL: a program can restore a ctime there
        assert not written, "a stat file was written where the ctime may not belong to the kernel"
    gate = repo.path / ".aigate" / "aigate_lite.py"
    os.utime(gate, None)                                                   # touched, same bytes: still approved
    assert vendored_commit(repo, tmp_path, "b.py").returncode == 0


# ---------------------------------------------------------------------------------------------------- core.hooksPath at commit time

def run_check_in_hook_dir(repo, where, **extra):
    env = person_env(repo, AIGATE_HOOK_DIR=str(where), **extra)
    return run_json(repo, "--staged", env=env)


def test_the_gate_flags_a_hook_that_runs_from_another_folder_fix_for_a_person_block_for_an_agent(repo, tmp_path):
    install_in(repo, "path")
    stage_one(repo)
    elsewhere = tmp_path / "copy"
    elsewhere.mkdir()
    person, proc = run_check_in_hook_dir(repo, elsewhere)
    assert ("gate.hook_modified", "(hooks dir)", "fix") in integrity(person) and proc.returncode == 1
    agent, proc = run_check_in_hook_dir(repo, elsewhere, CLAUDECODE="1")
    assert ("gate.hook_modified", "(hooks dir)", "block") in integrity(agent) and proc.returncode == 1
    here, proc = run_check_in_hook_dir(repo, hooks_dir(repo), CLAUDECODE="1")
    assert integrity(here) == [] and proc.returncode == 0
    nothing, proc = run_json(repo, "--staged", env=as_agent(repo))                    # not run by a hook: nothing to compare
    assert integrity(nothing) == [] and proc.returncode == 0


def test_a_hook_folder_spelled_the_way_sh_does_on_windows_is_the_same_folder(repo):
    install_in(repo, "path")
    stage_one(repo)
    here = str(hooks_dir(repo).resolve()).replace("\\", "/")
    spellings = [here]
    if os.name == "nt":                                                    # Git for Windows' sh prints /c/Users/..., any case
        spellings += ["/" + here[0].lower() + here[2:], here.lower()]
    for spelling in spellings:
        data, proc = run_check_in_hook_dir(repo, spelling, CLAUDECODE="1")
        assert integrity(data) == [] and proc.returncode == 0, spelling


@needs_sh
@pytest.mark.parametrize("how", ["-c", "GIT_CONFIG_COUNT"])
def test_a_copy_of_the_hooks_in_another_folder_does_not_pass_an_agents_commit(repo, tmp_path, how):
    install_in(repo, "path")
    copy = tmp_path / "copy"
    copy.mkdir()
    for kind in ("pre-commit", "pre-push", "commit-msg"):
        (copy / kind).write_bytes((hooks_dir(repo) / kind).read_bytes())
        (copy / kind).chmod(0o755)
    repo.write("a.py", "x = 1\n")
    repo.git("add", "a.py")
    base = person_env(repo, CLAUDECODE="1")
    if how == "-c":
        proc = repo.git("-c", f"core.hooksPath={copy.as_posix()}", "commit", "-q", "-m", "m", env=base, check=False)
    else:
        env = {**base, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": copy.as_posix()}
        proc = repo.git("commit", "-q", "-m", "m", env=env, check=False)
    assert proc.returncode != 0 and "(hooks dir)" in proc.stdout + proc.stderr, proc.stdout + proc.stderr
    plain = repo.git("commit", "-q", "-m", "m", env=base, check=False)
    assert plain.returncode == 0, plain.stdout + plain.stderr


# ---------------------------------------------------------------------------------------------------- nits

@needs_sh
def test_the_hook_knows_an_agent_that_only_the_config_declares(repo, tmp_path):
    repo.write(".aigate/lite.toml", 'version = 1\n[provenance]\nagent_env = ["MY_BOT"]\n')
    install_in(repo, "vendored")
    shim = tmp_path / "shim"
    shim.mkdir()
    marker = tmp_path / "ran"
    (shim / "sitecustomize.py").write_text(f"open({str(marker)!r}, 'w').write('x')\n", encoding="utf-8", newline="\n")
    done = vendored_commit(repo, tmp_path, "a.py", PYTHONPATH=str(shim), MY_BOT="1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert not marker.exists(), "a hook run by an agent the config declares must start Python with -I"
    done = vendored_commit(repo, tmp_path, "b.py", PYTHONPATH=str(shim))
    assert done.returncode == 0 and marker.exists()


def test_doctor_fails_for_our_own_hooks_without_a_record_even_when_a_manager_config_exists(repo):
    install_in(repo, "path")
    record_path(repo).unlink()
    (repo.path / ".pre-commit-config.yaml").write_text("repos: []\n", encoding="utf-8", newline="\n")
    row, _ = doctor_row(repo)
    assert row["status"] == "fail" and "record" in row["detail"], row
    for kind in ("pre-commit", "pre-push", "commit-msg"):                    # the hooks are not ours any more: the manager runs
        (hooks_dir(repo) / kind).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
    row, _ = doctor_row(repo)
    assert row["status"] == "ok" and "pre-commit framework" in row["detail"], row


def test_the_agent_next_line_does_not_send_the_agent_to_an_allow_entry_for_a_hook_finding(repo):
    install_in(repo, "path")
    append(hooks_dir(repo) / "pre-push", "\necho extra\n")
    stage_one(repo)
    proc = repo.run("check", "--staged", "--offline", "--color", "never", env=as_agent(repo))
    nxt = [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.startswith("next:")]
    assert proc.returncode == 1 and len(nxt) == 1, proc.stdout + proc.stderr
    assert "allow" not in nxt[0] and "stop and ask the human" in nxt[0] and "setup" in nxt[0] and "trust --gate" in nxt[0], nxt
    person = repo.run("check", "--staged", "--offline", "--color", "never", env=person_env(repo))
    assert "next:" in person.stdout + person.stderr


# -- the stat file is believed only where the ctime is the kernel's
def test_the_loader_never_takes_the_stat_file_on_windows_macos_or_wsl():
    loader = aigate.hook_loader_for(True)
    line = next(ln for ln in loader.splitlines() if ln.lstrip().startswith("key = None if") and "read_key()" in ln)
    for part in ("NT", "not trusted", 'sys.platform == "darwin"', '"microsoft" in os.uname().release.lower()'):
        assert part in line, (part, line)


def platform_wrapper(tmp_path, prelude):
    """An interpreter for the hook (AIGATE_PYTHON) that runs the loader after `prelude`, so a Linux machine behaves like macOS or WSL
    for the loader's platform tests."""
    wrapper = tmp_path / "python-wrapper"
    wrapper.write_text(f"#!{sys.executable}\nimport os, sys\nargs = sys.argv[1:]\ni = args.index('-c')\n"
                       f"args[i + 1] = {prelude!r} + chr(10) + args[i + 1]\nos.execv({sys.executable!r}, [{sys.executable!r}] + args)\n",
                       encoding="utf-8", newline="\n")
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    return wrapper


WSL_PRELUDE = ("import os as _o\n_r = _o.uname()\n_o.uname = lambda: _o.uname_result((_r.sysname, _r.nodename, "
               "'5.15.153.1-microsoft-standard-WSL2', _r.version, _r.machine))")
DARWIN_PRELUDE = "import sys as _s\n_s.platform = 'darwin'"


@posix_only
@needs_sh
@pytest.mark.parametrize("prelude", [WSL_PRELUDE, DARWIN_PRELUDE], ids=["wsl", "darwin"])
def test_a_validly_signed_stat_file_for_an_edited_gate_is_not_believed_on_wsl_or_macos(repo, tmp_path, prelude):
    """What a Windows program does on WSL: edits the gate in place and sets size, mtime and ctime back, so a stat file written for
    the old bytes still matches. The test writes the signed stat file such an edit leaves matching (it has the real key) and
    runs the person's commit with the loader told it runs on WSL or macOS: the hash is taken, the edited gate does not run."""
    install_in(repo, "vendored")
    assert vendored_commit(repo, tmp_path, "ok.py").returncode == 0
    gate = repo.path / ".aigate" / "aigate_lite.py"
    approved = digest(gate)
    sentinel = repo.path / "S"
    same_size_edit(gate)
    st = os.stat(gate)
    sig = f"{st.st_size} {st.st_mtime_ns} {st.st_ino} {st.st_ctime_ns}"
    script = repo.git("rev-parse", "--show-toplevel").stdout.strip() + "/.aigate/aigate_lite.py"
    mac = hmac.new(key_path(repo).read_bytes(), f"seen {sig} {approved} {script}".encode(), "sha256").hexdigest()
    folder = cache_dir(repo) / "pycache"
    folder.mkdir(mode=0o700, exist_ok=True)
    name = "aigate_lite.{}.seen".format(importlib.util.source_hash(script.encode()).hex())
    (folder / name).write_bytes(f"{sig} {approved} {mac}\n".encode())
    proc = vendored_commit(repo, tmp_path, "b.py", AIGATE_PYTHON=str(platform_wrapper(tmp_path, prelude)))
    assert proc.returncode != 0 and not sentinel.exists() and "approved" in proc.stdout + proc.stderr, proc.stdout + proc.stderr


def test_an_agents_block_for_a_missing_record_says_no_record_was_found_not_that_it_is_gone(repo):
    install_in(repo, "path")
    record_path(repo).unlink()                                             # as if none had ever been written
    data, proc = staged(repo, env=as_agent(repo))
    rows = [f for f in data["findings"] if f["rule"] == "gate.hook_missing" and f["path"] == "(hook record)"]
    assert rows and proc.returncode == 1, data["findings"]
    assert "no record" in rows[0]["message"] and "was found" in rows[0]["message"] and "is gone" not in rows[0]["message"]
    assert "ask the human to run: aigate-lite setup" in json_hint(rows[0])


def json_hint(finding):
    return finding.get("hint") or finding.get("fix") or finding.get("next") or str(finding)


@posix_only
@needs_sh
def test_a_hook_run_without_a_working_dirname_still_knows_its_own_folder(repo, tmp_path):
    """macOS CI ran the hooks with a PATH that holds no dirname: the hook then took the working directory for its own folder and a
    person's clean commit was stopped as 'git ran the hooks from another folder'. The folder is found with shell built-ins only."""
    for mode in ("path", "vendored"):
        install_in(repo, mode)
        bin_dir = tmp_path / f"bin-{mode}"
        bin_dir.mkdir()
        (bin_dir / "dirname").write_bytes(b"#!/bin/sh\nexit 127\n")                      # what a PATH without dirname looks like
        (bin_dir / "dirname").chmod(0o755)
        stage_one(repo, f"{mode}.py")
        keep = [os.path.dirname(shutil.which("git")), os.path.dirname(SH)]
        env = {**repo.env, **person_env(repo), "PATH": os.pathsep.join([str(bin_dir), *keep])}
        proc = subprocess.run([SH, str(hooks_dir(repo) / "pre-commit")], cwd=repo.path, env=env, text=True, capture_output=True)
        assert proc.returncode == 0 and "gate.hook_modified" not in proc.stdout + proc.stderr, proc.stdout + proc.stderr
        repo.git("reset", "-q")
