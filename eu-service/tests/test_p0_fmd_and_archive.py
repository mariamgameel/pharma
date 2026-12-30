"""Regression tests for EU FMD Art. 30 3rd-scan block, Art. 29 double-dispense block, 8y XRechnung archive, & API key."""

from __future__ import annotations

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.main import app, storage


class TestEuP0Hardening(unittest.TestCase):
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

    def test_fmd_art30_blocks_third_scan_and_art29_blocks_double_dispense(self):
        payload = {"tenant_id": "t1", "gtin": "04012345678901", "serial_no": "SN-999", "batch_no": "B1", "expiry_date": "2028-01-01"}
        # 1st scan: decommissioned
        self.assertEqual(self.client.post("/api/v1/eu/fmd/decommission", json=payload).status_code, 200)
        # 2nd scan: Art. 30 hard stop
        self.assertEqual(self.client.post("/api/v1/eu/fmd/decommission", json=payload).status_code, 409)
        # 3rd scan: MUST STILL BE BLOCKED (regression for critical safety bug)
        r3 = self.client.post("/api/v1/eu/fmd/decommission", json=payload)
        self.assertEqual(r3.status_code, 409)

        # Art. 29 offline scan cannot be double-dispensed while buffered
        offline_pack = {**payload, "serial_no": "SN-OFF-1", "repository_online": False}
        self.assertEqual(self.client.post("/api/v1/eu/fmd/decommission", json=offline_pack).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/eu/fmd/decommission", json=offline_pack).status_code, 409)

    def test_xrechnung_8y_archive_and_invalid_xml_422_and_api_key(self):
        res = self.client.post(
            "/api/v1/eu/xrechnung/generate",
            json={
                "tenant_id": "t1",
                "invoice_id": "XR-2026-99",
                "issue_date": "2026-12-29",
                "seller_name": "Apotheke Berlin",
                "seller_vat_id": "DE123456789",
                "buyer_name": "Klinik GmbH",
                "buyer_leitweg_id": "991-12345-67",
                "net_total": 300.0,
            },
        )
        self.assertEqual(res.status_code, 200)
        status = self.client.get("/api/v1/eu/status", params={"tenant_id": "t1"}).json()
        self.assertEqual(status["xrechnung_archived_8y"], 1)

        bad_xml = self.client.post("/api/v1/eu/xrechnung/parse", json={"tenant_id": "de-1", "xml": "<broken"})
        self.assertEqual(bad_xml.status_code, 422)

        os.environ["NEXUS_SERVICE_API_KEY"] = "secret-eu-key"
        self.assertEqual(self.client.post("/api/v1/eu/datev/export", json={"entries": []}).status_code, 401)
        self.assertEqual(
            self.client.post("/api/v1/eu/datev/export", json={"entries": []}, headers={"X-API-Key": "secret-eu-key"}).status_code,
            200,
        )


if __name__ == "__main__":
    unittest.main()
