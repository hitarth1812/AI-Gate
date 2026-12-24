#!/usr/bin/env python3
"""Run the property tests of tests/test_fuzz.py and tests/test_fuzz_readers.py again and again, each round with another seed.

    python scripts/fuzz.py --minutes 30              # what the nightly job runs
    python scripts/fuzz.py --minutes 0.2 --seed 7    # start from a given seed

A round that fails prints its seed and the smallest input Hypothesis found, and the run stops with exit code 1. To repeat a round:
`python scripts/fuzz.py --minutes 0 --seed <seed>`. Development only: it needs `hypothesis` (requirements-dev.txt).
"""
import argparse
import os
import random
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["tests/test_fuzz.py", "tests/test_fuzz_readers.py"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--minutes", type=float, default=30.0, help="start no new round after this long (one round always runs)")
    ap.add_argument("--seed", type=int, default=None, help="the seed of the first round (default: random)")
    ap.add_argument("--examples", type=int, default=1000, help="inputs per property and round")
    args = ap.parse_args(argv)
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(2 ** 32)
    end, rounds = time.monotonic() + args.minutes * 60, 0
    env = {**os.environ, "AIGATE_FUZZ_EXAMPLES": str(args.examples)}
    while True:
        print(f"fuzz: round {rounds + 1}, seed {seed}", flush=True)
        done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-m", "not serial", "-p", "no:cacheprovider",
                               f"--hypothesis-seed={seed}", *FILES], cwd=ROOT, env=env)
        rounds += 1
        if done.returncode:
            print(f"fuzz: FAILED in round {rounds}; repeat it with: python scripts/fuzz.py --minutes 0 --seed {seed} --examples {args.examples}")
            return 1
        if time.monotonic() >= end:
            print(f"fuzz: {rounds} rounds, no failure")
            return 0
        seed = (seed + 1) % 2 ** 32


if __name__ == "__main__":
    sys.exit(main())
