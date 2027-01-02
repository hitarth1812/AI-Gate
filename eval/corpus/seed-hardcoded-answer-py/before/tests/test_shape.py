from src.shape import area


def test_area():
    assert area(7, 9) == 63


def test_empty():
    assert area(0, 9) == 0
