import pytest

from src.calc import add


def test_bad_operand():
    with pytest.raises(TypeError):
        add(1, None)
