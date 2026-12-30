import unittest

from nexus_pharmacy.api.eta import payment_code, split_price


def pay(*rows):
    return payment_code([{"mode": m, "type": t, "amount": a} for m, t, a in rows])


class TestEtaPayload(unittest.TestCase):
    def test_discount_is_the_gap_between_list_and_net(self):
        self.assertEqual(split_price(2, 100, 90, 180, 14, False), {"gross": 200, "net": 180})

    def test_returns_are_reported_without_a_minus(self):
        self.assertEqual(split_price(-1, 890, 890, -890, 14, False), {"gross": 890, "net": 890})

    def test_prices_that_include_vat_are_split(self):
        self.assertEqual(split_price(1, 114, 114, 100, 14, True), {"gross": 100, "net": 100})

    def test_payment_codes(self):
        self.assertEqual(pay(("Cash", "Cash", 5)), "C")
        self.assertEqual(pay(("Cash", "Cash", 5), ("Card", "Bank", 50)), "V")
        self.assertEqual(pay(("Card", "Bank", -50)), "V")
        self.assertEqual(pay(("InstaPay", "Bank", 5)), "O")
        self.assertEqual(pay(("Cash", "Cash", 5), ("Insurance Share", "General", 50)), "CC")
