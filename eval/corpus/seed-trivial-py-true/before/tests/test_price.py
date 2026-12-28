from shop.price import price


def test_empty():
    assert price([]) == 0
