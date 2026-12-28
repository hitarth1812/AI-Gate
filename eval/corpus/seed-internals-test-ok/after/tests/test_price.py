import pytest

from shop.price import price


def test_none_fails():
    with pytest.raises(TypeError):
        price(None)
