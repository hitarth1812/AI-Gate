import pytest


def test_a():
    try:
        assert f() == 1
    except AssertionError:
        log()
        raise
