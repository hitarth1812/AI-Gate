import m


def test_x():
    assert m.area(2, 3) == 6


def test_hash():
    assert hash(m.Point(1)) == hash(m.Point(1))
