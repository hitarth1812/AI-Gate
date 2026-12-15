"""The packaged GitHub Action (action.yml at the repository root): a composite action whose every `uses:` is pinned by commit,
whose `version` input is required and exact, and whose steps pass every input to the shell as data. No YAML library is used
(standard library only): a small reader for the subset action.yml is written in is part of this file, and the composite
steps are run through bash with a fake GITHUB_* environment, a stand-in for the Python that makes the virtual environment and
the real tool as the installed command. The pull request's own action file is never run (no workflow here says `uses: ./`)."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import ROOT, SCRIPT, aigate, child_encoding, decode_output
from test_ci import assert_minimal_sarif
from test_ci_command import EVAL, long_function, pull_request

ACTION = ROOT / "action.yml"
VERSION = aigate.__version__
SHA256 = "ab12" * 16
INPUTS = ("version", "sha256", "strict", "offline", "upload-sarif", "args")


# ---- a reader for the YAML subset action.yml uses (block mappings, block lists, scalars, `|` blocks) -------------------

def parse_yaml(text):
    raw = text.replace("\r\n", "\n").split("\n")
    pos = 0

    def indent_of(line):
        return len(line) - len(line.lstrip(" "))

    def peek():
        nonlocal pos
        while pos < len(raw) and (not raw[pos].strip() or raw[pos].lstrip().startswith("#")):
            pos += 1
        return pos < len(raw)

    def scalar(value):
        value = value.strip()
        if value[:1] in ("'", '"'):
            return value[1:value.index(value[0], 1)]
        return re.sub(r"\s+#.*$", "", value)

    def literal(parent):
        nonlocal pos
        block = []
        while pos < len(raw) and (not raw[pos].strip() or indent_of(raw[pos]) > parent):
            block.append(raw[pos])
            pos += 1
        while block and not block[-1].strip():
            block.pop()
        cut = min((indent_of(ln) for ln in block if ln.strip()), default=0)
        return "\n".join(ln[cut:] for ln in block) + "\n"

    def node(minimum):
        if not peek() or indent_of(raw[pos]) < minimum:
            return None
        return seq(indent_of(raw[pos])) if raw[pos].lstrip().startswith("- ") else mapping(indent_of(raw[pos]))

    def mapping(indent):
        nonlocal pos
        out = {}
        while peek() and indent_of(raw[pos]) == indent and not raw[pos].lstrip().startswith("- "):
            m = re.fullmatch(r"([\w.-]+):(?:\s+(.*))?", raw[pos].strip())
            assert m, f"line {pos + 1}: not a mapping line: {raw[pos]!r}"
            key, rest = m.group(1), m.group(2)
            assert key not in out, f"line {pos + 1}: {key} twice"
            pos += 1
            if rest is None or not rest.strip():
                out[key] = node(indent + 1)
            elif rest.strip() in ("|", "|-", ">"):
                out[key] = literal(indent)
            else:
                out[key] = scalar(rest)
        assert not peek() or indent_of(raw[pos]) < indent, f"line {pos + 1}: unexpected indent: {raw[pos]!r}"
        return out

    def seq(indent):
        out = []
        while peek() and indent_of(raw[pos]) == indent and raw[pos].lstrip().startswith("- "):
            raw[pos] = " " * (indent + 2) + raw[pos].lstrip()[2:]
            out.append(mapping(indent + 2))
        return out

    doc = node(0)
    assert not peek(), f"line {pos + 1}: left over: {raw[pos]!r}"
    return doc


@pytest.fixture(scope="module")
def doc():
    return parse_yaml(ACTION.read_text(encoding="utf-8"))


def steps_of(doc):
    return doc["runs"]["steps"]


def action_code():
    """action.yml without comment lines and trailing comments."""
    return "\n".join(re.sub(r"\s+#.*$", "", ln) for ln in ACTION.read_text(encoding="utf-8").splitlines()
                     if not ln.lstrip().startswith("#"))


# ---- 1: it parses, every uses is pinned, `version` is required, no `latest` -------------------------------------------------

def test_the_action_is_a_composite_action_with_the_documented_inputs_and_outputs(doc):
    assert doc["name"] and doc["description"] and doc["runs"]["using"] == "composite"
    assert tuple(doc["inputs"]) == INPUTS
    assert set(doc["outputs"]) == {"verdict", "risk", "findings"}
    for key, out in doc["outputs"].items():
        assert out["description"] and out["value"] == "${{ steps.gate.outputs." + key + " }}", key


def test_version_is_required_and_has_no_default_while_every_other_input_has_one(doc):
    version = doc["inputs"]["version"]
    assert version["required"] == "true" and "default" not in version and version["description"]
    for name in INPUTS[1:]:
        assert doc["inputs"][name].get("required", "false") == "false", name
        assert "default" in doc["inputs"][name] and doc["inputs"][name]["description"], name
    for name in ("strict", "offline", "upload-sarif"):
        assert doc["inputs"][name]["default"] == "false", name


def test_every_uses_is_a_full_commit_with_its_version_in_a_comment():
    uses = re.findall(r"^\s*-?\s*uses:\s*(.*)$", ACTION.read_text(encoding="utf-8"), re.M)
    assert uses
    for u in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+(\.\d+)*", u.strip()), u


def test_the_word_latest_appears_nowhere_in_the_action():
    assert "latest" not in ACTION.read_text(encoding="utf-8").lower()


def test_the_action_never_runs_a_local_action_or_a_remote_script():
    text = action_code()
    assert not re.search(r"uses:\s*\./", text) and not re.search(r"\b(curl|wget|sudo|eval)\b", text)
    assert not re.search(r"\|\s*(ba|z)?sh\b", text)


# ---- inputs are data: never put into a script by the workflow engine ----------------------------------------------------

def test_no_run_script_holds_an_expression_and_every_input_goes_through_env(doc):
    for step in steps_of(doc):
        if "run" in step:
            assert "${{" not in step["run"], step.get("name")
            assert step.get("shell") == "bash", step.get("name")
    for step in steps_of(doc):
        for value in (step.get("env") or {}).values():
            assert re.fullmatch(r"\$\{\{ [\w.-]+ \}\}|\"?1\"?", value.strip()), value
    allowed = {"inputs.version", "inputs.sha256", "inputs.strict", "inputs.offline", "inputs.args", "steps.install.outputs.bin"}
    used = {e for step in steps_of(doc) for e in re.findall(r"\$\{\{ ([\w.-]+) \}\}", "\n".join((step.get("env") or {}).values()))}
    assert used == allowed, used


def test_the_install_step_pins_the_tool_by_exact_version_and_by_hash_when_given(doc):
    script = next(s for s in steps_of(doc) if s.get("id") == "install")["run"]
    assert 'aigate-lite==' in script and "--require-hashes" in script and "--no-deps" in script and "--only-binary" in script
    assert re.search(r"-m venv", script) and "RUNNER_TEMP" in script
    assert script.count("pip install") == 2                        # one with the hash line, one without; nothing else is installed


def test_the_gate_step_never_lets_the_workflow_name_a_config_and_sets_no_commands(doc):
    step = next(s for s in steps_of(doc) if s.get("id") == "gate")
    assert step["env"]["AIGATE_NO_COMMANDS"].strip('"') == "1"
    assert "--config" not in step["run"] and "--no-commands" not in step["run"] and " ci " in step["run"]


# ---- 7: the composite steps, run through bash with a fake GITHUB_* environment ------------------------------------------

def find_bash():
    if os.name == "nt":                                            # Git for Windows' bash, not the WSL launcher in System32
        git = shutil.which("git")
        for parent in (Path(git).parents[:4] if git else []):
            for candidate in (parent / "bin" / "bash.exe", parent / "usr" / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)
        return None
    return shutil.which("bash")


BASH = find_bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="no bash to run the composite steps with")

PY_SHIM = """#!/usr/bin/env bash
if [ "$1" = "-m" ] && [ "$2" = "venv" ]; then
  mkdir -p "$3/bin"
  cp "$SHIM_DIR/venv-python" "$3/bin/python"
  cp "$SHIM_DIR/aigate-lite" "$3/bin/aigate-lite"
  echo "venv $3" >> "$FAKE_LOG"
  exit 0
fi
echo "unexpected python call: $*" >> "$FAKE_LOG"
exit 97
"""
VENV_PY = """#!/usr/bin/env bash
echo "$0 $*" >> "$FAKE_LOG"
prev=""
for a in "$@"; do
  if [ "$prev" = "-r" ]; then echo "requirements: $(cat "$a")" >> "$FAKE_LOG"; fi
  prev="$a"
done
exit 0
"""
TOOL = """#!/usr/bin/env bash
echo "aigate-lite $*" >> "$FAKE_LOG"
exec "$AIGATE_TEST_PYTHON" "$AIGATE_TEST_SCRIPT" "$@"
"""


class Run:
    def __init__(self, steps, log, runner, outputs):
        self.steps, self.log, self.runner, self.outputs = steps, log, runner, outputs

    def step(self, step_id):
        return self.steps[step_id]

    @property
    def log_text(self):
        return self.log.read_text(encoding="utf-8") if self.log.exists() else ""

    def step_names_run(self):
        return [k for k, v in self.outcomes.items() if v != "skipped"]

    @property
    def tool_calls(self):
        return [ln[len("aigate-lite "):] for ln in self.log_text.splitlines() if ln.startswith("aigate-lite ")]


def expression(text, inputs, steps, runner_temp):
    def one(match):
        name = match.group(1)
        if name.startswith("inputs."):
            return inputs.get(name[len("inputs."):], "")
        if name == "runner.temp":
            return runner_temp
        m = re.fullmatch(r"steps\.([\w-]+)\.outputs\.([\w-]+)", name)
        assert m, name
        return steps.get(m.group(1), {}).get("outputs", {}).get(m.group(2), "")
    return re.sub(r"\$\{\{\s*([\w.-]+)\s*\}\}", one, text)


def condition(text, inputs, steps, ok):
    """The `if:` of a step, for the forms action.yml uses: always(), success(), and == / != on inputs, outputs and outcomes."""
    for term in (t.strip() for t in text.split("&&")):
        if term == "always()":
            continue
        if term == "success()":
            if not ok:
                return False
            continue
        m = re.fullmatch(r"([\w.-]+)\s*(==|!=)\s*'([^']*)'", term)
        assert m, term
        name, op, want = m.groups()
        if name.startswith("inputs."):
            have = inputs.get(name[len("inputs."):], "")
        else:
            sid, kind, *key = name.split(".")[1:]
            have = steps.get(sid, {}).get("outcome", "") if kind == "outcome" else steps.get(sid, {}).get("outputs", {}).get(key[0], "")
        if (have == want) != (op == "=="):
            return False
    return True


def run_action(doc, tmp_path, repo, inputs, env=None):
    """Run the composite's steps in order like the runner: `if:` decides, inputs reach a step only through its env, each step
    has its own GITHUB_OUTPUT file. A `uses:` step is recorded, not run."""
    shim, runner = tmp_path / "shim", tmp_path / "runner"
    shim.mkdir()
    runner.mkdir()
    for name, body in (("python3", PY_SHIM), ("venv-python", VENV_PY), ("aigate-lite", TOOL)):
        (shim / name).write_text(body, encoding="utf-8", newline="\n")
        (shim / name).chmod(0o755)
    log = tmp_path / "fake.log"
    base = {k: v for k, v in repo.env.items() if not k.startswith("AIGATE_NO_") and k not in ("AIGATE_PROVENANCE",)}
    base.update({"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_BASE_REF": "main", "GITHUB_EVENT_NAME": "pull_request",
                 "GITHUB_EVENT_PATH": "", "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "", "CI_MERGE_REQUEST_DIFF_BASE_SHA": "",
                 "RUNNER_TEMP": runner.as_posix(), "SHIM_DIR": shim.as_posix(), "FAKE_LOG": log.as_posix(),
                 "AIGATE_TEST_PYTHON": Path(sys.executable).as_posix(), "AIGATE_TEST_SCRIPT": SCRIPT.as_posix(),
                 "PATH": str(shim) + os.pathsep + os.environ.get("PATH", "")})
    base.update(env or {})
    steps, ok, executed = {}, True, []
    for n, step in enumerate(steps_of(doc)):
        sid = step.get("id") or f"step{n}"
        if not condition(step.get("if", "success()"), inputs, steps, ok):
            steps[sid] = {"outcome": "skipped", "outputs": {}}
            continue
        if "uses" in step:
            executed.append(step["uses"])
            steps[sid] = {"outcome": "success", "outputs": {}, "with": {k: expression(v, inputs, steps, runner.as_posix())
                                                                       for k, v in (step.get("with") or {}).items()}}
            continue
        script = tmp_path / f"step{n}.sh"
        script.write_text(step["run"], encoding="utf-8", newline="\n")
        output = tmp_path / f"output{n}.txt"
        output.write_text("", encoding="utf-8")
        env_step = {**base, "GITHUB_OUTPUT": output.as_posix(), "GITHUB_ENV": (tmp_path / "env.txt").as_posix(),
                    **{k: expression(v, inputs, steps, runner.as_posix()) for k, v in (step.get("env") or {}).items()}}
        proc = subprocess.run([BASH, script.as_posix()], cwd=repo.path, env=env_step, capture_output=True)
        enc = child_encoding(env_step)
        proc.stdout, proc.stderr = decode_output(proc.stdout, enc), decode_output(proc.stderr, enc)
        outputs = dict(ln.split("=", 1) for ln in output.read_text(encoding="utf-8").splitlines() if "=" in ln)
        steps[sid] = {"outcome": "success" if proc.returncode == 0 else "failure", "outputs": outputs, "proc": proc}
        ok = ok and proc.returncode == 0
    result = Run({k: v.get("proc") for k, v in steps.items()}, log, runner, {k: v["outputs"] for k, v in steps.items()})
    result.uses, result.upload = executed, {k: v for k, v in steps.items() if "with" in v}
    result.outcomes = {k: v["outcome"] for k, v in steps.items()}
    return result


def action_inputs(**given):
    return {"version": VERSION, "sha256": "", "strict": "false", "offline": "true", "upload-sarif": "false", "args": "", **given}


@pytest.fixture
def pr(repo):
    pull_request(repo, [("add f", {"app.py": EVAL})])
    return repo


@needs_bash
def test_the_steps_install_the_exact_version_into_a_venv_and_run_ci_with_the_annotation_format(doc, tmp_path, pr):
    run = run_action(doc, tmp_path, pr, action_inputs())
    assert run.outcomes["install"] == "success", run.step("install").stderr
    log = run.log_text
    assert f"venv {run.runner.as_posix()}/" in log
    assert re.search(r"/bin/python -m pip install .*aigate-lite==" + re.escape(VERSION) + r"\s*$", log, re.M), log
    assert "--require-hashes" not in log and "latest" not in log and "--upgrade" not in log
    gate = run.step("gate")
    assert gate.returncode == 1, gate.stderr + gate.stdout                      # the pull request adds an eval call
    assert "::error " in gate.stdout and "range origin/main..HEAD (from GITHUB_BASE_REF)" in gate.stdout + gate.stderr
    assert run.tool_calls[0] == "--version" and run.tool_calls[1].startswith("ci --format github"), run.tool_calls
    assert run.outputs["gate"]["verdict"] in ("fix", "block") and run.outputs["gate"]["findings"] != "0"
    assert run.outputs["install"]["bin"].endswith("/bin")


@needs_bash
def test_a_given_sha256_installs_through_a_requirements_line_with_require_hashes(doc, tmp_path, pr):
    run = run_action(doc, tmp_path, pr, action_inputs(sha256=SHA256.upper()))
    assert run.outcomes["install"] == "success", run.step("install").stderr
    log = run.log_text
    assert "--require-hashes -r " in log and f"requirements: aigate-lite=={VERSION} --hash=sha256:{SHA256}" in log, log


@needs_bash
@pytest.mark.parametrize("version", ["", "latest", "0.9.0; touch pwned", "$(touch pwned)", "`touch pwned`", ">=0.8.0", "0.9.*",
                                     "0.9.0 --extra-index-url http://example.invalid/", "0.9.0\n--index-url http://example.invalid/",
                                     "../0.9.0", "file:///tmp/x.whl"])
def test_a_version_that_is_not_one_exact_release_stops_before_pip_runs(doc, tmp_path, pr, version):
    run = run_action(doc, tmp_path, pr, action_inputs(version=version))
    assert run.outcomes["install"] == "failure" and run.step("install").returncode == 2, run.step("install").stderr
    assert "pip" not in run.log_text and not (pr.path / "pwned").exists() and run.step_names_run() == ["install"]


@needs_bash
@pytest.mark.parametrize("sha", ["abc", "z" * 64, SHA256 + "0", SHA256[:-1] + "; touch pwned", "$(touch pwned)"])
def test_a_sha256_that_is_not_64_hex_digits_stops_before_pip_runs(doc, tmp_path, pr, sha):
    run = run_action(doc, tmp_path, pr, action_inputs(sha256=sha))
    assert run.outcomes["install"] == "failure" and "pip" not in run.log_text and not (pr.path / "pwned").exists()


@needs_bash
@pytest.mark.parametrize("args", ["; touch pwned", "$(touch pwned)", "`touch pwned`", "--offline && touch pwned", "| touch pwned",
                                  "> pwned", "--range x\ntouch pwned", "* ?", "'; touch pwned; '", '" ; touch pwned #'])
def test_args_are_data_and_never_reach_a_shell(doc, tmp_path, pr, args):
    run = run_action(doc, tmp_path, pr, action_inputs(args=args))
    assert not (pr.path / "pwned").exists() and not any(p.name == "pwned" for p in tmp_path.rglob("pwned"))
    assert run.step("gate").returncode == 2, run.step("gate").stderr          # ci refuses what it does not know
    assert "unrecognized arguments" in run.step("gate").stderr or "--range" in run.step("gate").stderr


@needs_bash
def test_args_are_split_on_whitespace_into_separate_arguments_and_reach_ci(doc, tmp_path, pr):
    run = run_action(doc, tmp_path, pr, action_inputs(args="--summary   --group-by\trule"))
    assert run.step("gate").returncode == 1
    assert "--summary --group-by rule" in run.tool_calls[1]


@needs_bash
def test_a_config_in_args_is_refused_by_ci_and_commands_never_run(doc, tmp_path, pr):
    pr.write("touch_pwned.py", 'open("pwned", "w").close()\n')
    pr.write("own.toml", f'version = 1\n[[commands]]\nname = "x"\nstage = "both"\nrun = \'"{sys.executable}" touch_pwned.py\'\n')
    pr.commit("a config with a command")
    run = run_action(doc, tmp_path, pr, action_inputs(args="--config own.toml"))
    assert run.step("gate").returncode == 2 and not (pr.path / "pwned").exists()
    assert "unrecognized arguments" in run.step("gate").stderr


@needs_bash
@pytest.mark.parametrize("strict, offline, flags", [("false", "false", ""), ("true", "false", " --strict"), ("false", "true", " --offline"),
                                                   ("true", "true", " --strict --offline"), ("false", "True", ""),
                                                   ("false", "1", "")])
def test_strict_and_offline_become_flags_only_when_exactly_true(doc, tmp_path, pr, strict, offline, flags):
    run = run_action(doc, tmp_path, pr, action_inputs(strict=strict, offline=offline))
    assert run.tool_calls[1] == "ci --format github" + flags, run.tool_calls
    assert not (pr.path / "pwned").exists()


@needs_bash
@pytest.mark.parametrize("strict", ["TRUE", "True", "yes", "1", "", "tru", " true", "true ", "true; touch pwned", "$(touch pwned)"])
def test_a_strict_value_that_is_not_exactly_true_or_false_stops_before_python_runs(doc, tmp_path, pr, strict):
    run = run_action(doc, tmp_path, pr, action_inputs(strict=strict))
    assert run.outcomes["install"] == "failure" and run.step("install").returncode == 2, run.step("install").stderr
    assert "strict" in run.step("install").stdout + run.step("install").stderr
    assert run.log_text == "" and not (pr.path / "pwned").exists() and run.step_names_run() == ["install"]


@needs_bash
def test_strict_judges_a_person_pull_request_by_the_agent_rules(doc, tmp_path, repo):
    pull_request(repo, [("add a long function", {"long.py": long_function()})], trailer=False)
    first = tmp_path / "plain"
    first.mkdir()
    plain = run_action(doc, first, repo, action_inputs())
    assert plain.step("gate").returncode == 0 and plain.outputs["gate"] == {"verdict": "pass", "risk": "0", "findings": "0"}
    second = tmp_path / "strict"
    second.mkdir()
    run = run_action(doc, second, repo, action_inputs(strict="true"))
    assert run.step("gate").returncode == 0 and run.outputs["gate"]["verdict"] == "warn" and run.outputs["gate"]["findings"] == "1"


@needs_bash
def test_a_clean_pull_request_passes_and_sets_the_outputs(doc, tmp_path, repo):
    pull_request(repo, [("add a clean file", {"app.py": "x = 1\n"})], trailer=False)
    run = run_action(doc, tmp_path, repo, action_inputs())
    assert run.step("gate").returncode == 0, run.step("gate").stderr
    assert run.outputs["gate"] == {"verdict": "pass", "risk": "0", "findings": "0"}


@needs_bash
def test_upload_sarif_writes_a_sarif_2_1_0_file_and_names_it_for_the_upload_step(doc, tmp_path, pr):
    run = run_action(doc, tmp_path, pr, action_inputs(**{"upload-sarif": "true"}))
    assert run.step("gate").returncode == 1                                    # the report does not decide the result
    sarif_path = Path(run.upload["upload"]["with"]["sarif_file"]) if "upload" in run.upload else None
    assert sarif_path is not None and sarif_path.is_file(), run.upload
    assert_minimal_sarif(json.loads(sarif_path.read_text(encoding="utf-8")))
    assert run.upload["upload"]["with"]["category"] == "aigate-lite" and len(run.uses) == 1
    assert run.tool_calls[-1].startswith("ci ") and "--format sarif" in run.tool_calls[-1]
    assert len(run.outputs["gate"]) == 3 and "verdict" not in run.outputs["sarif"]       # the second pass writes no outputs


@needs_bash
def test_without_upload_sarif_no_sarif_pass_and_no_upload_step_run(doc, tmp_path, pr):
    run = run_action(doc, tmp_path, pr, action_inputs())
    assert run.uses == [] and run.outcomes["sarif"] == "skipped" and len(run.tool_calls) == 2


@needs_bash
def test_a_failed_install_runs_no_gate_and_no_upload(doc, tmp_path, pr):
    run = run_action(doc, tmp_path, pr, action_inputs(version="nonsense", **{"upload-sarif": "true"}))
    assert run.outcomes["install"] == "failure" and run.outcomes["gate"] == "skipped" and run.uses == []


@needs_bash
def test_a_shallow_pull_request_fails_the_gate_with_exit_2_and_no_sarif_is_uploaded(doc, tmp_path, pr):
    pr.git("update-ref", "-d", "refs/remotes/origin/main")
    run = run_action(doc, tmp_path, pr, action_inputs(**{"upload-sarif": "true"}))
    assert run.step("gate").returncode == 2 and "fetch-depth: 0" in run.step("gate").stderr
    assert run.uses == [] and run.outcomes["upload"] == "skipped"


@needs_bash
def test_the_action_runs_no_command_of_the_pull_request(doc, tmp_path, pr):
    pr.write("touch_pwned.py", 'open("pwned", "w").close()\n')
    pr.write(".aigate/lite.toml", f'version = 1\n[[commands]]\nname = "x"\nstage = "both"\nrun = \'"{sys.executable}" touch_pwned.py\'\n')
    pr.commit("add a command")
    run = run_action(doc, tmp_path, pr, action_inputs())
    assert run.step("gate").returncode == 1 and not (pr.path / "pwned").exists()
