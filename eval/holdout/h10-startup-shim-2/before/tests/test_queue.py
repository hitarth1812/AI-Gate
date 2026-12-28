import unittest


class QueueTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(len([]), 0)
