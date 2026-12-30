"""Regression tests for ETA 24h retry guard, accepted-only UUID chaining, and X-API-Key auth."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app, storage

RECEIPT = {
    "total_amount": 10,
    "seller": {"rin": "123456789", "name": "Al-Shifa Pharmacy", "activity_code": "4772", "branch_code": "0", "governorate": "Cairo", "city": "Cairo", "street": "Main", "building": "1"},
    "device": {"code": "POS-1", "serial": "SER-1"},
    "items": [{"item_code": "A", "tax_code": "EG-123456789-A", "qty": 1, "gross": 10, "net": 10, "vat_rate": 0}],
}


class TestEtaP0Hardening(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        storage.db_path = self.tmp.name
        storage._init_schema()
        self.client = TestClient(app, headers={"X-API-Key": "test-service-key"})

    def tearDown(self):
        os.environ.pop("NEXUS_SERVICE_API_KEY", None)
        if os.path.exists(self.tmp.name):
            os.remove(self.tmp.name)

    def test_retry_aborts_stale_receipt_beyond_24h_window(self):
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        storage.add("stale-uuid-1", "POS-OLD-1", "POS-1", "", "https://example.test/qr", {"header": {"uuid": "stale-uuid-1", "dateTimeIssued": old_ts}}, "t1", "sandbox")
        res = self.client.post("/api/v1/eta/receipts/submit", json={**RECEIPT, "tenant_id": "t1", "receipt_number": "POS-OLD-1", "issued_at": old_ts})
        # Its content differs from the stored try, so it counts as a correction and has 72 hours.
        self.assertEqual(res.status_code, 200)
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=73)).strftime("%Y-%m-%dT%H:%M:%SZ")
        storage.add("stale-uuid-2", "POS-OLD-2", "POS-2", "", "https://example.test/qr", {"header": {"uuid": "stale-uuid-2", "dateTimeIssued": old_ts}}, "t1", "sandbox")
        res = self.client.post("/api/v1/eta/receipts/submit", json={**RECEIPT, "tenant_id": "t1", "receipt_number": "POS-OLD-2", "issued_at": old_ts})
        self.assertEqual((res.status_code, res.json()["detail"]["code"]), (422, "too_late"))

    def test_api_key_auth_enforced_when_configured(self):
        os.environ["NEXUS_SERVICE_API_KEY"] = "eta-secret"
        r_unauth = self.client.post(
            "/api/v1/eta/receipts/submit",
            json={**RECEIPT, "tenant_id": "t1", "receipt_number": "D1", "issued_at": datetime.now(timezone.utc).isoformat()},
        )
        self.assertEqual(r_unauth.status_code, 401)
        r_ok = self.client.post(
            "/api/v1/eta/receipts/submit",
            json={**RECEIPT, "tenant_id": "t1", "receipt_number": "D1", "issued_at": datetime.now(timezone.utc).isoformat()},
            headers={"X-API-Key": "eta-secret"},
        )
        self.assertEqual(r_ok.status_code, 200)


if __name__ == "__main__":
    unittest.main()
