import pytest

from src.calc import add


def test_bad_operand():
    with pytest.raises(Exception):
        add(1, None)
