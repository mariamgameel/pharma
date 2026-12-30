"""Regression tests for P0 security, privacy, VAT, notification, and multi-country compliance fixes."""

from __future__ import annotations

import json
import time
import unittest

from nexus_pharmacy.api.delivery import handle_whatsapp_bot_message
from nexus_pharmacy.api.loyalty_family import check_marketing_message_allowed
from nexus_pharmacy.api.notifications import get_target_roles_for_event
from nexus_pharmacy.api.pos import resolve_compliance_endpoint
from nexus_pharmacy.api.privacy import build_anonymized_label
from nexus_pharmacy.api.security import (
    approval_problem,
    issue_pin_approval_token,
    issue_till_proof,
    pin_problem,
    mask_sensitive_value,
    verify_pin_approval_token,
)
from nexus_pharmacy.nexus_pharmacy.report.egypt_vat_summary.egypt_vat_summary import classify_egypt_vat_line


class TestP0Hardening(unittest.TestCase):
    def test_till_proof_covers_exactly_what_was_approved(self):
        sale = {"type": "sale", "id": "S1", "items": [["A", "B1", 2, 15, 10]]}
        details = json.dumps(sale)
        ok = {"details": details, "proof": issue_till_proof("sara", details)}
        self.assertIsNone(approval_problem("sara", ok, {**sale, "items": [["A", "B1", 2.0, 15.0, 10.0]]}))
        for user, approval, real in (
            ("sara", None, sale),  # offline
            ("sara", {"details": details}, sale),
            ("sara", {**ok, "proof": "0" * 64}, sale),
            ("omar", ok, sale),  # someone else's proof
            ("sara", ok, {**sale, "id": "S2"}),  # reused on another sale
            ("sara", ok, {**sale, "items": [["A", "B1", 2, 15, 50]]}),  # bigger discount
            ("sara", ok, {**sale, "type": "count"}),
        ):
            self.assertIsNotNone(approval_problem(user, approval, real))

    def test_new_pins_must_be_digits_and_hard_to_guess(self):
        for bad in ("123", "1234567", "12a4", "", "1111", "1234", "9876", "\u0661\u0663\u0662\u0664"):
            self.assertIsNotNone(pin_problem(bad), bad)
        for good in ("4829", "5713", "112233"):
            self.assertIsNone(pin_problem(good), good)

    def test_pin_approval_token_and_masking(self):
        tok = issue_pin_approval_token("dr.sara@pharmacy.eg", "controlled_drug_sale", ttl_seconds=60)
        self.assertTrue(verify_pin_approval_token(tok, "dr.sara@pharmacy.eg", "controlled_drug_sale"))
        self.assertFalse(verify_pin_approval_token(tok, "other@pharmacy.eg", "controlled_drug_sale"))
        self.assertFalse(verify_pin_approval_token(tok, "dr.sara@pharmacy.eg", "stock_adjustment"))
        self.assertFalse(verify_pin_approval_token(tok, "dr.sara@pharmacy.eg", "controlled_drug_sale", now_ts=int(time.time()) + 120))
        self.assertEqual(mask_sensitive_value("29501011234821"), "••••••••••4821")

    def test_anonymized_label_hides_original_name(self):
        lbl = build_anonymized_label("Mona Hassan")
        self.assertTrue(lbl.startswith("ANONYMIZED-"))
        self.assertNotIn("Hassan", lbl)
        self.assertNotIn("Mona", lbl)

    def test_egypt_vat_line_classification_mixed_basket(self):
        cat_med, vat_med = classify_egypt_vat_line("Egypt Exempt 0%", 100.0)
        cat_cos, vat_cos = classify_egypt_vat_line("Egypt Standard VAT 14%", 100.0)
        self.assertIn("Exempt", cat_med)
        self.assertEqual(vat_med, 0.0)
        self.assertIn("14%", cat_cos)
        self.assertEqual(vat_cos, 14.0)

    def test_multi_country_compliance_endpoint_routing(self):
        u_eta, k_eta = resolve_compliance_endpoint("ETA e-Receipt", "http://eta:8010", "http://sa:8020", "http://eu:8040")
        u_zat, k_zat = resolve_compliance_endpoint("ZATCA Phase 2", "http://eta:8010", "http://sa:8020", "http://eu:8040")
        u_rsd, k_rsd = resolve_compliance_endpoint("SFDA RSD", "http://eta:8010", "http://sa:8020", "http://eu:8040")
        u_fmd, k_fmd = resolve_compliance_endpoint("EU FMD", "http://eta:8010", "http://sa:8020", "http://eu:8040")
        self.assertEqual((u_eta, k_eta), ("http://eta:8010/api/v1/eta/receipts/submit", "eta"))
        self.assertEqual((u_zat, k_zat), ("http://sa:8020/api/v1/zatca/invoices/submit", "zatca"))
        self.assertEqual((u_rsd, k_rsd), ("http://sa:8020/api/v1/sfda/rsd/events", "rsd"))
        self.assertEqual((u_fmd, k_fmd), ("http://eu:8040/api/v1/eu/fmd/decommission", "fmd"))

    def test_cold_chain_alert_targets_pharmacist(self):
        roles = get_target_roles_for_event("cold_chain_excursion")
        self.assertIn("Pharmacist", roles)
        self.assertIn("Branch Manager", roles)

    def test_saudi_pdpl_aliases_and_arabic_whatsapp_guard(self):
        for alias in ("Saudi Arabia", "KSA", "SA", "saudi"):
            allowed, _ = check_marketing_message_allowed(alias, True, True, True, "marketing")
            self.assertFalse(allowed, f"Saudi alias {alias} must block health marketing")

        reply = handle_whatsapp_bot_message("أفضل مضاد حيوي للبرد")
        self.assertEqual(reply["action"], "handoff_pharmacist")
        self.assertTrue(reply["requires_pharmacist"])


if __name__ == "__main__":
    unittest.main()
