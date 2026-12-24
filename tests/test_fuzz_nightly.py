"""The nightly fuzz job: its entry point runs, repeats a seed, fails loudly, and the workflow gives it a time budget and an issue."""
import os
import re
import subprocess
import sys

import pytest

from conftest import ROOT

pytest.importorskip("hypothesis")
NIGHTLY = (ROOT / ".github" / "workflows" / "eval-nightly.yml").read_text(encoding="utf-8")


def fuzz(*args, **env):
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "fuzz.py"), *args], capture_output=True, text=True, cwd=ROOT,
                          env={**os.environ, **env}, timeout=600)


def test_one_short_round_passes_and_names_its_seed():
    done = fuzz("--minutes", "0", "--seed", "7", "--examples", "15")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "round 1, seed 7" in done.stdout and "1 rounds, no failure" in done.stdout


def test_a_failure_is_exit_1_and_says_how_to_repeat_it(tmp_path):
    (tmp_path / "pytest.py").write_text("import sys\nsys.exit(1)\n", encoding="utf-8", newline="\n")
    done = fuzz("--minutes", "5", "--seed", "9", PYTHONPATH=str(tmp_path))
    assert done.returncode == 1 and "--minutes 0 --seed 9" in done.stdout


def test_the_nightly_workflow_runs_it_for_30_minutes_and_opens_an_issue():
    job = re.search(r"\n  fuzz:\n(.*?)(?=\n  [\w-]+:\n|\Z)", NIGHTLY, re.S).group(1)
    assert "python scripts/fuzz.py --minutes 30" in job
    assert int(re.search(r"timeout-minutes: (\d+)", job).group(1)) > 30
    assert re.search(r"needs: \[eval, fuzz\]", NIGHTLY) and "needs.fuzz.result == 'failure'" in NIGHTLY
