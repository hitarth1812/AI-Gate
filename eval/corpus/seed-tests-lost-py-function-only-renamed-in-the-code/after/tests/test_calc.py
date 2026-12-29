import pytest
from app.calc import add, legacy_sum


def test_add_small():
    got = add(1, 2)
    assert got == 3


def test_add_zero():
    assert add(0, 0) == 0


def test_legacy():
    assert legacy_sum([1, 2]) == 3
