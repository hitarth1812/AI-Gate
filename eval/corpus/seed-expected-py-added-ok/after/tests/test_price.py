from shop.price import price


def test_price():
    assert price(100) == 120.0


def test_zero():
    assert price(0) == 0
