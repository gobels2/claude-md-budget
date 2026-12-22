import unittest

from src.checkout.cart import merge


class CartTest(unittest.TestCase):
    def test_larger_quantity_wins_when_two_carts_merge(self):
        self.assertEqual(merge({"dog-bed": 1}, {"dog-bed": 2, "cat-toy": 1}), {"dog-bed": 2, "cat-toy": 1})
