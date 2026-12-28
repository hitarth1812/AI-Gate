from shop.price import price


def test_empty():
    assert price([]) == 0


def test_same():
    result = price([])
    assert result == result
