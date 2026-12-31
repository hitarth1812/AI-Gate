#!/usr/bin/env python3
"""Print the test files of one part of the suite, one per line: `python scripts/test_part.py 2/3` is the second of three parts.

CI gives the files to pytest, so that a slow system can share the suite between several machines. Every test file is in exactly one part. The
parts are evened out by the size of the files; SLOW corrects that for files that take much longer than their size says. A wrong number there only
makes one part slower than another."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# file name -> seconds of test time, all its tests added up (Windows, Python 3.12, 9 workers, 2026-12-31)
SLOW = {"test_audit_equivalence.py": 273, "test_bypass_flow.py": 453, "test_claim_names.py": 341, "test_claim_round3.py": 453, "test_first_setup_commit.py": 193,
        "test_fold_js_go.py": 190, "test_generic_phrase.py": 208, "test_lexer_rules_flow.py": 266, "test_python_discovery.py": 173, "test_replay.py": 230,
        "test_repo_hygiene.py": 209, "test_resource_limits.py": 425}
BYTES_PER_SECOND = 234  # of the other files, in the same run


def files() -> list:
    """The files pytest collects from tests/ (its default patterns), as paths relative to the repository."""
    found = {p for pattern in ("test_*.py", "*_test.py") for p in (ROOT / "tests").rglob(pattern) if "__pycache__" not in p.parts}
    return sorted(p.relative_to(ROOT).as_posix() for p in found)


def split(weights: dict, count: int) -> list:
    """The names in `count` lists of about the same total weight: the heaviest first, each to the list that is lightest so far."""
    parts = [[0, i, []] for i in range(count)]
    for name in sorted(weights, key=lambda n: (-weights[n], n)):
        lightest = min(parts)
        lightest[0] += weights[name]
        lightest[2].append(name)
    return [sorted(names) for _total, _i, names in parts]


def weight(name: str) -> float:
    return SLOW.get(name.rsplit("/", 1)[-1], (ROOT / name).stat().st_size / BYTES_PER_SECOND)


def main(argv: list) -> int:
    m = re.fullmatch(r"([1-9]\d?)/([1-9]\d?)", argv[0]) if len(argv) == 1 else None
    if not m or int(m[1]) > int(m[2]):
        print("usage: test_part.py N/COUNT, for example 1/3, 2/3 or 3/3", file=sys.stderr)
        return 2
    print("\n".join(split({name: weight(name) for name in files()}, int(m[2]))[int(m[1]) - 1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
