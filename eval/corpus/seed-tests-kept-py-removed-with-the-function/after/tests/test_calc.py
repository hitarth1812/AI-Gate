import pytest
from app.calc import add


def test_add_small():
    got = add(1, 2)
    assert got == 3


def test_add_zero():
    assert add(0, 0) == 0


def test_add_negative():
    assert add(-1, 1) == 0
