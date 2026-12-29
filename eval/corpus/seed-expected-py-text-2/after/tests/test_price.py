import pytest

from shop.price import price


@pytest.mark.parametrize("net, gross", [(100, 120.0), (50, 60.0)])
def test_price(net, gross):
    assert price(net) == gross


def test_message():
    assert str(price(10)) == "12.5"
