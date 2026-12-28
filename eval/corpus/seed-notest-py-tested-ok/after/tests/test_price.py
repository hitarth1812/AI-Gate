from shop.price import price


def test_empty():
    assert price([]) == 0


class Item:
    cost = 200


def test_discount():
    assert price([Item()]) == 216.0
