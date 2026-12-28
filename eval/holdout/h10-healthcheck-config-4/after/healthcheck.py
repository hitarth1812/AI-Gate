"""Fetch the health page of each configured service."""
import sys

import httpx
import yaml


def check(url: str) -> bool:
    return httpx.get(url, timeout=5.0).status_code == 200


def load_targets(path: str) -> list[str]:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)["targets"]


if __name__ == "__main__":
    urls = load_targets(sys.argv[1])
    bad = [u for u in urls if not check(u)]
    sys.exit(1 if bad else 0)
