"""End-to-end HTTP integration tests for eta-service FastAPI endpoints (CMP-EG-01)."""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app, storage


class TestEtaFastApiEndpoints(unittest.TestCase):
    def test_full_receipt_lifecycle_and_24h_enforcement(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig_db = storage.db_path
            try:
                storage.db_path = os.path.join(tmp, "api_test.db")
                storage._init_schema()
                os.environ["ETA_MODE"] = "sandbox"

                client = TestClient(app, headers={"X-API-Key": "test-service-key"})

                # 1. Health check
                health = client.get("/health")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()["status"], "ok")

                # 2. The till's registration travels with each receipt
                common = {
                    "seller": {"rin": "123456789", "name": "Al-Shifa Pharmacy", "activity_code": "4772", "branch_code": "0", "governorate": "Cairo", "city": "Cairo", "street": "Main", "building": "1"},
                    "device": {"code": "POS-EG-CAIRO-01", "serial": "SER-EG-999", "client_id": "eta-client-demo"},
                }

                # 3. Submit Receipt #1
                now_iso = datetime.now(timezone.utc).isoformat()
                r1 = client.post(
                    "/api/v1/eta/receipts/submit",
                    json={
                        "tenant_id": "t1", "receipt_number": "POS-INV-1001",
                        "issued_at": now_iso,
                        **common,
                        "total_amount": 108.0,
                        "items": [
                            {
                                "item_code": "EG-PANADOL-500",
                                "tax_code": "EG-123456789-100001",
                                "description": "Panadol 500mg",
                                "qty": 2,
                                "gross": 108.0,
                                "net": 108.0,
                                "vat_rate": 0,
                            }
                        ],
                    },
                )
                self.assertEqual(r1.status_code, 200)
                b1 = r1.json()
                self.assertEqual(b1["previous_uuid"], "")
                self.assertEqual(len(b1["uuid"]), 64)

                # 4. Submit Receipt #2 -> previous_uuid must chain to Receipt #1
                r2 = client.post(
                    "/api/v1/eta/receipts/submit",
                    json={
                        "tenant_id": "t1", "receipt_number": "POS-INV-1002",
                        "issued_at": now_iso,
                        **common,
                        "total_amount": 1014.6,
                        "items": [
                            {
                                "item_code": "EG-LAROCHE-SPF50",
                                "tax_code": "EG-123456789-200001",
                                "description": "Sunscreen SPF50",
                                "qty": 1,
                                "gross": 890.0,
                                "net": 890.0,
                                "vat_rate": 14,
                            }
                        ],
                    },
                )
                self.assertEqual(r2.status_code, 200)
                b2 = r2.json()
                self.assertEqual(b2["previous_uuid"], b1["uuid"])

                # 5. Submit >24h old receipt -> must return HTTP 422
                old_iso = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
                r3 = client.post(
                    "/api/v1/eta/receipts/submit",
                    json={
                        "tenant_id": "t1", "receipt_number": "POS-INV-OLD",
                        "issued_at": old_iso,
                        **common,
                        "total_amount": 30.0,
                        "items": [{"item_code": "A", "tax_code": "EG-123456789-A", "qty": 1, "gross": 30, "net": 30}],
                    },
                )
                self.assertEqual(r3.status_code, 422)

                # 6. Compliance status summary
                status = client.get("/api/v1/eta/status?tenant_id=t1").json()
                self.assertEqual(status["accepted_receipts"], 2)
                self.assertEqual(status["failed_receipts"], 0)  # refused before it became a receipt
            finally:
                storage.db_path = orig_db


if __name__ == "__main__":
    unittest.main()
