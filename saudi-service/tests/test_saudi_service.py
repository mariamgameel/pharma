"""Unit & FastAPI HTTP integration tests for Saudi Compliance Service (ZATCA Ph2, SFDA RSD, NPHIES FHIR R4)."""

import os
import tempfile
import unittest
from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.main import app, storage
from app.zatca import ZATCA_GENESIS_PIH, decode_zatca_tlv_qr


class TestSaudiComplianceService(unittest.TestCase):
    def test_zatca_icv_pih_chain_and_tlv_qr_and_rsd_and_nphies(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig_db = storage.db_path
            try:
                storage.db_path = os.path.join(tmp, "saudi_test.db")
                storage._init_schema()
                client = TestClient(app, headers={"X-API-Key": "test-service-key"})

                # 1. ZATCA Invoice #1 -> ICV=1, PIH=genesis
                r1 = client.post(
                    "/api/v1/zatca/invoices/submit",
                    json={
                        "tenant_id": "ksa-1", "invoice_number": "KSA-INV-001",
                        "branch_code": "RIYADH-01",
                        "seller_name": "Al-Nahdi Demo Pharmacy",
                        "seller_vat_no": "300123456700003",
                        "net_total": 100.0,
                        "vat_total": 15.0,
                        "grand_total": 115.0,
                        "items": [{"item_code": "SFDA-1", "description": "Cosmetic Cream", "qty": 1, "line_total": 100.0}],
                    },
                )
                self.assertEqual(r1.status_code, 200)
                b1 = r1.json()
                self.assertEqual(b1["icv"], 1)
                self.assertEqual(b1["previous_invoice_hash"], ZATCA_GENESIS_PIH)
                self.assertIn("<Invoice", b1["ubl_xml"])

                tlv = decode_zatca_tlv_qr(b1["qr_code_b64"])
                self.assertEqual(tlv[1], "Al-Nahdi Demo Pharmacy")
                self.assertEqual(tlv[2], "300123456700003")
                self.assertEqual(tlv[4], "115.00")
                self.assertEqual(tlv[5], "15.00")
                self.assertEqual(tlv[6], b1["invoice_hash_b64"])

                # 2. ZATCA Invoice #2 -> ICV=2, PIH == Invoice #1 hash
                r2 = client.post(
                    "/api/v1/zatca/invoices/submit",
                    json={
                        "tenant_id": "ksa-1", "invoice_number": "KSA-INV-002",
                        "branch_code": "RIYADH-01",
                        "is_b2b": True,
                        "seller_name": "Al-Nahdi Demo Pharmacy",
                        "seller_vat_no": "300123456700003",
                        "net_total": 200.0,
                        "vat_total": 0.0,
                        "grand_total": 200.0,
                        "items": [{"item_code": "SFDA-2", "description": "Registered Rx Drug", "qty": 2, "line_total": 200.0}],
                    },
                )
                self.assertEqual(r2.status_code, 200)
                b2 = r2.json()
                self.assertEqual(b2["icv"], 2)
                self.assertEqual(b2["previous_invoice_hash"], b1["invoice_hash_b64"])
                self.assertEqual(b2["status"], "cleared_sandbox")

                # 3. SFDA RSD dispense event
                rsd = client.post(
                    "/api/v1/sfda/rsd/events",
                    json={
                        "tenant_id": "ksa-1", "event_type": "dispense",
                        "pharmacy_gln": "6281000000012",
                        "prescription_id": "WASF-9988",
                        "packs": [{"gtin": "06281234567890", "serial_no": "SN-KSA-001", "batch_no": "B1", "expiry_date": "2028-01-01"}],
                    },
                )
                self.assertEqual(rsd.status_code, 200)
                self.assertEqual(rsd.json()["message"]["eventType"], "DISPENSE")

                # 4. SFDA 6-month shortage notice check
                future_200d = (date.today() + timedelta(days=200)).isoformat()
                sh = client.post(
                    "/api/v1/sfda/shortage-notices",
                    json={"tenant_id": "ksa-1", "item_code": "INSULIN-GLARGINE", "sfda_code": "SFDA-991", "expected_interruption_date": future_200d, "reason": "Manufacturer delay"},
                )
                self.assertEqual(sh.status_code, 200)
                self.assertTrue(sh.json()["meets_sfda_6_month_rule"])

                # 5. NPHIES FHIR R4 Eligibility & Claim
                elig = client.post(
                    "/api/v1/nphies/eligibility",
                    json={
                        "tenant_id": "ksa-1",
                        "provider_license": "PRV-101",
                        "insurer_id": "BUPA-KSA",
                        "patient_national_id": "1012345678",
                        "member_card_no": "MEM-555",
                        "policy_number": "POL-VIP-1",
                    },
                )
                self.assertEqual(elig.status_code, 200)
                self.assertEqual(elig.json()["fhir_bundle"]["resourceType"], "Bundle")

                claim = client.post(
                    "/api/v1/nphies/claims",
                    json={
                        "tenant_id": "ksa-1",
                        "provider_license": "PRV-101",
                        "insurer_id": "BUPA-KSA",
                        "patient_national_id": "1012345678",
                        "member_card_no": "MEM-555",
                        "items": [{"sfda_code": "SFDA-2", "description": "Rx Drug", "qty": 1, "unit_price": 100.0, "insurer_share": 80.0}],
                    },
                )
                self.assertEqual(claim.status_code, 200)
                self.assertEqual(claim.json()["fhir_claim"]["total"]["value"], 80.0)
            finally:
                storage.db_path = orig_db


if __name__ == "__main__":
    unittest.main()
