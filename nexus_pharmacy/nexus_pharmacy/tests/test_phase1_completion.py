"""Unit tests for Phase 1 completion: Reports, Stock Count variances, and Notification rules."""

import unittest

from nexus_pharmacy.api.notifications import get_target_roles_for_event
from nexus_pharmacy.api.stock_count import calculate_stock_count_variances
from nexus_pharmacy.nexus_pharmacy.report.batch_profit_report.batch_profit_report import compute_item_profit_row
from nexus_pharmacy.nexus_pharmacy.report.slow_movers_dead_stock.slow_movers_dead_stock import classify_movement_speed


class TestPhase1Completion(unittest.TestCase):
    def test_batch_profit_row(self):
        row = compute_item_profit_row("EG-PAN-500", "Panadol 500mg", "OTC", 10, 540.0, 410.0)
        self.assertEqual(row["gross_profit"], 130.0)
        self.assertEqual(row["margin_pct"], 24.07)

    def test_slow_movers_and_dead_stock(self):
        self.assertEqual(classify_movement_speed(20, 0), "Dead Stock (0 sales / 90d)")
        self.assertEqual(classify_movement_speed(20, 2), "Slow Mover")
        self.assertEqual(classify_movement_speed(20, 12), "Healthy")

    def test_stock_count_variances(self):
        res = calculate_stock_count_variances(
            [
                {"item_code": "A", "batch_no": "B1", "system_qty": 10, "counted_qty": 8, "unit_cost": 25.0},
                {"item_code": "B", "batch_no": "B2", "system_qty": 5, "counted_qty": 5, "unit_cost": 10.0},
                {"item_code": "C", "batch_no": "B3", "system_qty": 4, "counted_qty": 6, "unit_cost": 15.0},
            ]
        )
        self.assertEqual(res["lines_with_variance"], 2)
        self.assertEqual(res["total_variance_value"], -20.0)

    def test_notification_roles(self):
        self.assertIn("Pharmacist", get_target_roles_for_event("quarantine_return_pending"))
        self.assertIn("Pharmacy Owner", get_target_roles_for_event("eta_submission_failed"))


if __name__ == "__main__":
    unittest.main()
