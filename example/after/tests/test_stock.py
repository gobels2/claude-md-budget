import unittest

from src.stock.reservations import HOLD_MINUTES


class StockTest(unittest.TestCase):
    def test_a_reservation_holds_for_15_minutes(self):
        self.assertEqual(HOLD_MINUTES, 15)
