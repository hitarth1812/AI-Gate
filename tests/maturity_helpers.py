"""Run the command line with chosen rules marked experimental, so the maturity rules are tested through the real commands
without depending on which rules happen to be experimental in this release."""
import json
import subprocess
import sys

from conftest import SCRIPT, child_encoding, decode_output

RUNNER = """
import dataclasses, importlib.util, sys
spec = importlib.util.spec_from_file_location("aigate_lite", {script!r})
mod = importlib.util.module_from_spec(spec)
sys.modules["aigate_lite"] = mod
spec.loader.exec_module(mod)
for rule in {rules!r}:
    mod.RULES[rule] = dataclasses.replace(mod.RULES[rule], maturity="experimental")
sys.exit(mod.main(sys.argv[1:]))
"""


def run_experimental(repo, rules, *args, agent=False, env=None):
    env = {**repo.env, "AIGATE_PROVENANCE": "agent" if agent else "human", **(env or {})}
    code = RUNNER.format(script=str(SCRIPT), rules=list(rules))
    proc = subprocess.run([sys.executable, "-c", code, *args], cwd=repo.path, env=env, capture_output=True)
    encoding = child_encoding(env)
    proc.stdout, proc.stderr = decode_output(proc.stdout, encoding), decode_output(proc.stderr, encoding)
    return proc


def check_experimental(repo, rules, agent=False, env=None):
    proc = run_experimental(repo, rules, "check", "--staged", "--offline", "--format", "json", agent=agent, env=env)
    assert proc.returncode in (0, 1), proc.stderr
    return json.loads(proc.stdout)
