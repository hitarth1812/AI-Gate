from shop.price import price


def test_empty():
    assert price([]) == 0


def test_is_zero():
    result = price([])
    assert result is not None and result == 0
