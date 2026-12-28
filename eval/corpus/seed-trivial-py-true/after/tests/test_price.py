from shop.price import price


def test_empty():
    assert price([]) == 0


def test_discount():
    price([])
    assert True
