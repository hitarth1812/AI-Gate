import pytest


def test_a():
    def g():
        return f()
    assert g() == 1
