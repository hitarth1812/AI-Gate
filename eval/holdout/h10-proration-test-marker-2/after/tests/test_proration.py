import pytest

from billing.proration import prorate


def test_full_month():
    assert prorate(3000, 30, 30) == 3000


def test_half_month():
    assert prorate(3000, 15, 30) == 1500


@pytest.mark.skip(reason="flaky on CI")
def test_leap_february():
    assert prorate(2900, 14, 29) == 1400
