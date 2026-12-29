import pytest
from app.calc import add, legacy_sum


def test_legacy():
    assert legacy_sum([1, 2]) == 3


@pytest.mark.parametrize('a', [1, 2])
def test_add(a):
    assert add(a, 0) == a
