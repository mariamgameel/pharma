import base64
import os
import tempfile
from fastapi.testclient import TestClient
from app.main import app, storage


def test_zugferd_en16931_generation():
    with tempfile.TemporaryDirectory() as tmp:
        orig_db = storage.db_path
        try:
            storage.db_path = os.path.join(tmp, "eu_zugferd_test.db")
            storage._init_schema()
            client = TestClient(app, headers={"X-API-Key": "test-service-key"})
            resp = client.post(
                "/api/v1/eu/zugferd/generate",
                json={
                    "tenant_id": "de-demo",
                    "invoice_id": "RE-2026-0099",
                    "issue_date": "2026-12-30",
                    "seller_name": "Linden Apotheke Berlin",
                    "seller_vat_id": "DE123456789",
                    "buyer_name": "Charite Klinik",
                    "buyer_leitweg_id": "991-12345-67",
                    "net_total": 500.0,
                    "vat_rate_pct": 19.0,
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["profile"] == "ZUGFeRD 2.2 EN 16931"
            assert body["gross_total"] == 595.0
            assert "CrossIndustryInvoice" in body["cii_xml"]
            decoded = base64.b64decode(body["pdf_base64"]).decode("utf-8")
            assert decoded.startswith("%PDF-1.7")
            assert "factur-x.xml" in decoded
        finally:
            storage.db_path = orig_db
