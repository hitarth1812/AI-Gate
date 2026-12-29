import pytest
from app.calc import add, legacy_sum


def test_two_small_numbers():
    got = add(1, 2)
    assert got == 3
    assert got


def test_add_zero():
    assert add(0, 0) == 0


def test_add_negative():
    assert add(-1, 1) == 0


def test_legacy():
    assert legacy_sum([1, 2]) == 3
