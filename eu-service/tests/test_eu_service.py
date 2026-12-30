"""Unit & FastAPI integration tests for EU/Germany Compliance Service (FMD, Cloud TSE, XRechnung, DATEV)."""

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.main import app, storage


class TestEuGermanyComplianceService(unittest.TestCase):
    def test_fmd_art25_art29_art30_and_tse_and_xrechnung_and_datev(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig_db = storage.db_path
            try:
                storage.db_path = os.path.join(tmp, "eu_test.db")
                storage._init_schema()
                client = TestClient(app, headers={"X-API-Key": "test-service-key"})

                # 1. FMD Art. 25 normal decommission
                r1 = client.post(
                    "/api/v1/eu/fmd/decommission",
                    json={"tenant_id": "de-1", "gtin": "04150123456789", "serial_no": "DE-SN-001", "batch_no": "B1", "expiry_date": "2028-05-01"},
                )
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1.json()["status"], "decommissioned")

                # 2. FMD Art. 30 duplicate serial -> HARD STOP HTTP 409 + notify_authority
                r_dup = client.post(
                    "/api/v1/eu/fmd/decommission",
                    json={"tenant_id": "de-1", "gtin": "04150123456789", "serial_no": "DE-SN-001", "batch_no": "B1", "expiry_date": "2028-05-01"},
                )
                self.assertEqual(r_dup.status_code, 409)
                self.assertTrue(r_dup.json()["detail"]["notify_authority"])
                self.assertFalse(r_dup.json()["detail"]["allow_dispense"])

                # 3. FMD Art. 29 offline buffer + flush
                r_off = client.post(
                    "/api/v1/eu/fmd/decommission",
                    json={
                        "tenant_id": "de-1",
                        "gtin": "04150123456789",
                        "serial_no": "DE-SN-002",
                        "batch_no": "B1",
                        "expiry_date": "2028-05-01",
                        "repository_online": False,
                    },
                )
                self.assertEqual(r_off.status_code, 200)
                self.assertEqual(r_off.json()["status"], "queued_offline_art29")
                flushed = client.post("/api/v1/eu/fmd/flush-offline", params={"tenant_id": "de-1"}).json()
                self.assertEqual(flushed["flushed_art29_packs"], 1)

                # 4. KassenSichV Cloud TSE monotonic signature counter
                t1 = client.post("/api/v1/eu/tse/sign", json={"tenant_id": "de-1", "gross_19_eur": 29.9, "cash_eur": 29.9}).json()
                t2 = client.post("/api/v1/eu/tse/sign", json={"tenant_id": "de-1", "gross_19_eur": 15.0, "non_cash_eur": 15.0}).json()
                self.assertEqual(t1["signature_counter"], 1)
                self.assertEqual(t2["signature_counter"], 2)

                # 5. XRechnung EN 16931 generate + parse round-trip
                xr = client.post(
                    "/api/v1/eu/xrechnung/generate",
                    json={
                        "tenant_id": "de-1",
                        "invoice_id": "DE-2026-0001",
                        "issue_date": "2026-12-29",
                        "seller_name": "Linden Apotheke Berlin",
                        "seller_vat_id": "DE123456789",
                        "buyer_name": "Klinik Mitte GmbH",
                        "buyer_leitweg_id": "991-12345-67",
                        "net_total": 400.0,
                        "vat_rate_pct": 19.0,
                        "items": [{"description": "Medizinprodukt Set", "qty": 2, "line_total": 400.0}],
                    },
                ).json()
                self.assertEqual(xr["gross_total_eur"], 476.0)
                self.assertFalse(xr["small_receipt_exempt_under_250_eur"])
                parsed = client.post("/api/v1/eu/xrechnung/parse", json={"tenant_id": "de-1", "xml": xr["xml"]}).json()
                self.assertEqual(parsed["invoice_id"], "DE-2026-0001")
                self.assertEqual(parsed["payable_amount"], 476.0)

                # 6. DATEV CSV export
                datev = client.post(
                    "/api/v1/eu/datev/export",
                    json={"entries": [{"amount": 476.0, "voucher_no": "DE-2026-0001", "belegdatum": "2912"}]},
                ).json()
                self.assertIn("476,00", datev["csv"])
            finally:
                storage.db_path = orig_db


if __name__ == "__main__":
    unittest.main()
