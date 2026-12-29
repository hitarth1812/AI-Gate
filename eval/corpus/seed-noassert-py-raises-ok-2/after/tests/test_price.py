import pytest

from shop.price import price


def test_price():
    assert price(100) == 120.0


def test_text_fails():
    with pytest.raises(TypeError):
        price("x")
