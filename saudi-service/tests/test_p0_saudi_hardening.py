"""Regression tests for Saudi ZATCA genesis PIH, Tag 9 TLV QR, FHIR R4 Claim validity, and bad shortage date 422."""

from __future__ import annotations

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.main import app, storage
from app.zatca import ZATCA_GENESIS_PIH, decode_zatca_tlv_qr


class TestSaudiP0Hardening(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        storage.db_path = self.tmp.name
        storage._init_schema()
        self.client = TestClient(app, headers={"X-API-Key": "test-service-key"})

    def tearDown(self):
        if os.path.exists(self.tmp.name):
            os.remove(self.tmp.name)

    def test_zatca_genesis_pih_and_tag9_qr(self):
        self.assertEqual(
            ZATCA_GENESIS_PIH,
            "NWZlY2ViNjZmZmM4NmYzOGQ5NTI3ODZjNmQ2OTZjNzljMmRiYzIzOWRkNGU5MWI0NjcyOWQ3M2EyN2ZiNTdlOQ==",
        )
        res = self.client.post(
            "/api/v1/zatca/invoices/submit",
            json={
                "tenant_id": "ksa-1",
                "invoice_number": "INV-KSA-1",
                "seller_name": "Al-Nahdi Demo Pharmacy",
                "seller_vat_no": "300123456700003",
                "net_total": 100.0,
                "vat_total": 15.0,
                "grand_total": 115.0,
            },
        )
        self.assertEqual(res.status_code, 200)
        decoded = decode_zatca_tlv_qr(res.json()["qr_code_b64"])
        self.assertIn(9, decoded)

    def test_nphies_fhir_omits_null_prescription_and_persists_claim(self):
        res = self.client.post(
            "/api/v1/nphies/claims",
            json={
                "tenant_id": "ksa-1",
                "provider_license": "LIC-1",
                "insurer_id": "BUPA",
                "patient_national_id": "1012345678",
                "member_card_no": "M-1",
                "items": [{"item_code": "A", "qty": 1, "unit_price": 50, "insurer_share": 40}],
            },
        )
        self.assertEqual(res.status_code, 200)
        claim = res.json()["fhir_claim"]
        self.assertNotIn("prescription", claim)
        self.assertIn("priority", claim)
        summary = self.client.get("/api/v1/saudi/status", params={"tenant_id": "ksa-1"}).json()
        self.assertEqual(summary["nphies_claims"], 1)

    def test_shortage_notice_bad_date_returns_422(self):
        res = self.client.post(
            "/api/v1/sfda/shortage-notices",
            json={"tenant_id": "ksa-1", "item_code": "X", "sfda_code": "S1", "expected_interruption_date": "not-a-date", "reason": "test"},
        )
        self.assertEqual(res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
