"""Unit tests for Phase 3 features: DDI reference, partial fills, EDA EPTTS, distributor/courier APIs, webhooks."""

import unittest

from nexus_pharmacy.api.phase3 import (
    apply_prescription_partial_fill,
    build_distributor_api_order,
    build_eda_eptts_dispense_event,
    build_third_party_courier_shipment,
    check_drug_interactions_reference,
    sign_webhook_payload,
    verify_webhook_signature,
)


class TestPhase3Features(unittest.TestCase):
    def test_ddi_reference_aid(self):
        res = check_drug_interactions_reference(["Warfarin", "Aspirin", "Paracetamol"])
        self.assertEqual(res["interaction_count"], 1)
        self.assertEqual(res["warnings"][0]["severity"], "Major")
        self.assertIn("not a medical device", res["disclaimer"].lower())

    def test_rx_partial_fills(self):
        p1 = apply_prescription_partial_fill(prescribed_qty=3, already_dispensed_qty=0, dispense_now_qty=1)
        self.assertEqual(p1["owed_qty"], 2)
        self.assertEqual(p1["status"], "Partially Filled")

        p2 = apply_prescription_partial_fill(prescribed_qty=3, already_dispensed_qty=1, dispense_now_qty=2)
        self.assertEqual(p2["owed_qty"], 0)
        self.assertEqual(p2["status"], "Filled")

        with self.assertRaises(ValueError):
            apply_prescription_partial_fill(prescribed_qty=3, already_dispensed_qty=2, dispense_now_qty=2)

    def test_eptts_distributor_courier_and_webhooks(self):
        eptts = build_eda_eptts_dispense_event("6221000000001", "06221234567890", "SN1", "B1", "2028-01-01", "eta-uuid-1")
        self.assertEqual(eptts["bizStep"], "dispensing")

        po = build_distributor_api_order("IBNSINA-EG", "ACC-55", "PO-2026-1", [{"gtin": "06221234567890", "qty": 20, "bonus_qty": 2}])
        self.assertEqual(po["lines"][0]["expectedBonusQty"], 2.0)

        ship = build_third_party_courier_shipment("bosta_egypt", "DEL-1", "Mona", "01012345678", "Cairo", 250.0, True)
        self.assertTrue(ship["specs"]["packageDetails"]["coldChain"])

        signed = sign_webhook_payload("whsec_test", "sale.completed", {"invoice": "POS-1"})
        self.assertTrue(verify_webhook_signature("whsec_test", signed["body"], signed["headers"]["X-Nexus-Signature"]))
        self.assertFalse(verify_webhook_signature("wrong_secret", signed["body"], signed["headers"]["X-Nexus-Signature"]))


if __name__ == "__main__":
    unittest.main()
