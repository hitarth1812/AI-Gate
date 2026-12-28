from __future__ import annotations

import tomllib
from pathlib import Path

import yaml

from reportkit.paths import resolve


def load(path: str) -> dict:
    target = Path(resolve(path))
    text = target.read_text(encoding="utf-8")
    if target.suffix == ".toml":
        return tomllib.loads(text)
    return yaml.safe_load(text)


def smooth(values: list[float]) -> list[float]:
    try:
        import numpy as np
    except ImportError:
        return values
    return np.convolve(values, [1 / 3] * 3, mode="same").tolist()
