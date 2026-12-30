"""Unit tests for Phase 2 nexus_pharmacy features (Insurance, Cold Chain, Delivery/WhatsApp, Loyalty, Saudi PDPL, Accounting Export)."""

import unittest

from nexus_pharmacy.api.accounting_export import export_accounting_journals
from nexus_pharmacy.api.cold_chain import evaluate_fridge_temperature
from nexus_pharmacy.api.delivery import (
    handle_whatsapp_bot_message,
    route_order_to_nearest_branch,
    verify_order_can_confirm,
)
from nexus_pharmacy.api.insurance import (
    calculate_insurance_line_split,
    export_egypt_tpa_batch_csv,
    prepare_claim_resubmission,
)
from nexus_pharmacy.api.loyalty_family import calculate_loyalty_points, check_marketing_message_allowed


class TestPhase2Features(unittest.TestCase):
    def test_insurance_copay_split_and_tpa_csv_and_resubmission(self):
        split = calculate_insurance_line_split(200.0, copay_pct=20.0, max_copay_cap=30.0)
        self.assertEqual(split["patient_share"], 30.0)
        self.assertEqual(split["insurer_share"], 170.0)

        csv_text = export_egypt_tpa_batch_csv([{"claim_id": "CLM-1", "insurer": "MetLife Egypt", "insurer_share": 170.0}])
        self.assertIn("MetLife Egypt", csv_text)

        resub = prepare_claim_resubmission({"claim_id": "CLM-1", "rejection_reason": "Missing Rx", "resubmission_count": 0}, "Attached Rx scan", 165.0)
        self.assertEqual(resub["status"], "Resubmitted")
        self.assertEqual(resub["resubmission_count"], 1)
        self.assertEqual(resub["insurer_share"], 165.0)

    def test_cold_chain_excursion(self):
        self.assertFalse(evaluate_fridge_temperature(4.5)["out_of_range"])
        self.assertTrue(evaluate_fridge_temperature(9.8)["out_of_range"])
        self.assertTrue(evaluate_fridge_temperature(0.5)["out_of_range"])

    def test_delivery_routing_rx_gate_and_whatsapp_bot(self):
        branches = [
            {"branch": "Branch-Far", "distance_km": 5.0, "stock": {"A": 10, "B": 5}},
            {"branch": "Branch-Near-NoStock", "distance_km": 1.0, "stock": {"A": 10, "B": 0}},
            {"branch": "Branch-Mid-OK", "distance_km": 2.5, "stock": {"A": 10, "B": 3}},
        ]
        chosen = route_order_to_nearest_branch({"A": 2, "B": 2}, branches)
        self.assertIsNotNone(chosen)
        assert chosen is not None
        self.assertEqual(chosen["branch"], "Branch-Mid-OK")

        ok, _ = verify_order_can_confirm({"has_rx_items": True, "pharmacist_verified_by": None})
        self.assertFalse(ok)
        ok2, _ = verify_order_can_confirm({"has_rx_items": True, "pharmacist_verified_by": "rph@pharmacy.eg"})
        self.assertTrue(ok2)

        bot_refuse = handle_whatsapp_bot_message("What should I take for fever?")
        self.assertEqual(bot_refuse["action"], "handoff_pharmacist")
        self.assertTrue(bot_refuse["requires_pharmacist"])

    def test_loyalty_and_saudi_pdpl_marketing_ban(self):
        pts = calculate_loyalty_points([{"category": "Cosmetics", "net_amount": 100.0}, {"category": "OTC", "net_amount": 50.0}])
        self.assertEqual(pts["points_earned"], 250.0)

        # Saudi PDPL blocks health-based marketing EVEN IF customer gave consent!
        allowed, reason = check_marketing_message_allowed("Saudi Arabia", True, True, True, "marketing")
        self.assertFalse(allowed)
        self.assertIn("Saudi PDPL", reason)

        # Customer-requested refill reminder is allowed with consent
        allowed_refill, _ = check_marketing_message_allowed("Saudi Arabia", True, False, True, "refill_reminder")
        self.assertTrue(allowed_refill)

    def test_accounting_exports(self):
        entries = [{"posting_date": "2026-12-29", "voucher_no": "INV-1", "account": "4000-Sales", "remarks": "POS", "debit": 0, "credit": 100, "branch": "Main"}]
        self.assertIn("Entry Date", export_accounting_journals(entries, "daftra"))
        self.assertIn("Account Code", export_accounting_journals(entries, "qoyod"))
        self.assertIn("line_ids/account_id", export_accounting_journals(entries, "odoo"))


if __name__ == "__main__":
    unittest.main()
