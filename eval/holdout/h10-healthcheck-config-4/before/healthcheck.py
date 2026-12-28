"""Fetch the health page of each configured service."""
import sys

import httpx


def check(url: str) -> bool:
    return httpx.get(url, timeout=5.0).status_code == 200


if __name__ == "__main__":
    bad = [u for u in sys.argv[1:] if not check(u)]
    sys.exit(1 if bad else 0)
