from shop.price import price


def test_price():
    assert price(100) == 120.0


def test_big_price():
    price(10_000_000)
