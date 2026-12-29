import pytest
from app.calc import add, legacy_sum


def test_legacy():
    assert legacy_sum([1, 2]) == 3


@pytest.mark.parametrize('a,b,want', [
    (1, 2, 3),
    (0, 0, 0),
    (-1, 1, 0),
])
def test_add(a, b, want):
    assert add(a, b) == want
