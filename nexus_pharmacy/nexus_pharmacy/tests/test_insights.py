import unittest

from nexus_pharmacy.api.insights import expiry_risks, forecast_error, pairs, reorder


class TestInsights(unittest.TestCase):
    def test_reorder_when_stock_will_not_last(self):
        # 4 a day, 10 left: 2 days. Needs 24 days x 4 = 96, less 10 = 86 units = 43 packs of 2.
        r = reorder([4.0] * 28, 10, 0, 3, 2)
        self.assertEqual((r["days_left"], r["packs"], r["packs_low"], r["packs_high"], r["error_pct"]), (2, 43, 43, 43, 0))

    def test_no_order_when_enough_is_here_or_coming(self):
        self.assertIsNone(reorder([4.0] * 28, 40, 0, 3, 2))
        self.assertIsNone(reorder([4.0] * 28, 0, 40, 3, 2))
        self.assertIsNone(reorder([0.0] * 28, 0, 0, 3, 2))
        self.assertIsNone(reorder([], 0, 0, 3, 2))

    def test_uneven_sales_widen_the_range(self):
        r = reorder([0.0, 8.0] * 14, 10, 0, 3, 1)
        self.assertLess(r["packs_low"], r["packs"])
        self.assertGreater(r["packs_high"], r["packs"])

    def test_returns_lower_the_order(self):
        # 28 sold, 14 returned on a day of their own: half a unit a day, 12 for 24 days.
        self.assertEqual(reorder([28.0, -14.0] + [0.0] * 26, 0, 0, 3, 1)["packs"], 12)

    def test_forecast_error(self):
        self.assertIsNone(forecast_error([1.0] * 20))
        self.assertEqual(forecast_error([1.0] * 21 + [2.0] * 7), 50.0)

    def test_expiry_counts_sales_once_across_batches(self):
        a, b = {"batch_no": "A", "days": 10, "qty": 15}, {"batch_no": "B", "days": 20, "qty": 15}
        # 1 a day: 10 of A by day 10, then 10 more of B by day 20.
        self.assertEqual([(r["batch_no"], r["at_risk"]) for r in expiry_risks([b, a], 1.0)], [("A", 5), ("B", 5)])

    def test_expired_and_far_batches(self):
        rows = [{"batch_no": "OLD", "days": 0, "qty": 3}, {"batch_no": "FAR", "days": 400, "qty": 9}]
        self.assertEqual([(r["batch_no"], r["at_risk"]) for r in expiry_risks(rows, 5.0)], [("OLD", 3)])

    def test_pairs_need_enough_sales_and_more_than_chance(self):
        self.assertEqual(pairs([{"A", "B"}] * 10), [])
        found = pairs([{"A", "B"}] * 10 + [{"A"}] * 5 + [{"C"}] * 45)
        self.assertEqual([(p["first"], p["second"], p["share_pct"]) for p in found], [("B", "A", 100)])
        self.assertEqual(pairs([{"A", "B"}] * 60), [])
