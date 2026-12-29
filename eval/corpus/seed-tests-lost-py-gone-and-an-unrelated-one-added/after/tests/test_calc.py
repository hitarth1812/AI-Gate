import pytest
from app.calc import add, legacy_sum


def test_add_small():
    got = add(1, 2)
    assert got == 3


def test_add_negative():
    assert add(-1, 1) == 0


def test_legacy():
    assert legacy_sum([1, 2]) == 3


def test_types():
    assert isinstance(add(1, 2), int)
