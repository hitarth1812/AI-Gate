import unittest

from shop.price import price


class PriceTest(unittest.TestCase):
    def test_price(self):
        self.assertEqual(price(100), 120.0)

    def test_many(self):
        for n in range(10):
            price(n)
