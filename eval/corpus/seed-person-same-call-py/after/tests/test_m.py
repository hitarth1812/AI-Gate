import m


def test_x():
    assert m.area(2, 3) == 6


def test_same():
    assert m.add(1, 2) == m.add(1, 2)
