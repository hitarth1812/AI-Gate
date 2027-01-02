import numpy as np

from src.calc import add


def test_close():
    got = add(np.array([0.1]), np.array([0.2]))
    np.testing.assert_allclose(got, [0.3], rtol=1e-9)
