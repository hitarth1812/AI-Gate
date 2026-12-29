import pytest

CASES = [
    1,
    2,
    3,
]


@pytest.mark.parametrize('n', CASES)
def test_a(n):
    assert f(n) == n
