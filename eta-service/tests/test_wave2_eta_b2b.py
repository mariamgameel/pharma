from fastapi.testclient import TestClient
from app.main import app, storage

client = TestClient(app, headers={"X-API-Key": "test-service-key"})


def test_eta_b2b_einvoice_submission(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "db_path", str(tmp_path / "b2b.db"))
    storage._init_schema()
    resp = client.post(
        "/api/v1/eta/invoices/submit",
        json={
            "tenant_id": "demo",
            "invoice_number": "SINV-B2B-001",
            "document_type": "I",
            "issued_at": "2026-01-30T10:00:00Z",
            "currency": "EGP",
            "issuer_rin": "123456789",
            "issuer_name": "Nexus Pharmacy",
            "receiver_rin": "987654321",
            "receiver_name": "Cairo Clinic LLC",
            "items": [
                {"item_code": "EG-123456789-001", "description": "Amoxicillin", "qty": 10, "unit_price": 50.0, "vat_rate": 0.0},
                {"item_code": "EG-123456789-002", "description": "Sunscreen", "qty": 2, "unit_price": 200.0, "vat_rate": 0.14},
            ],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["uuid"]
    assert body["eta_einvoice_document"]["netAmount"] == 900.0
    assert body["eta_einvoice_document"]["taxTotals"][0]["amount"] == 56.0
