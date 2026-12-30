from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app, headers={"X-API-Key": "test-service-key"})


def test_zatca_csr_csid_and_nphies_reconcile():
    csr_resp = client.post(
        "/api/v1/zatca/onboarding/csr",
        json={
            "org_name": "Nexus Pharmacy KSA",
            "vat_no": "300000000000003",
            "branch_name": "Riyadh Main",
            "serial_number": "POS-KSA-001",
        },
    )
    assert csr_resp.status_code == 200
    csr_b64 = csr_resp.json()["csr_base64"]

    csid_resp = client.post(
        "/api/v1/zatca/onboarding/csid",
        json={"csr_base64": csr_b64, "otp": "123456", "stage": "compliance"},
    )
    assert csid_resp.status_code == 200
    assert csid_resp.json()["status"] == "compliance_csid_issued_sandbox"

    rec_resp = client.post(
        "/api/v1/nphies/reconcile",
        json={
            "tenant_id": "ksa-1",
            "provider_license": "PRV-1001",
            "insurer_id": "INS-BUPA",
            "payment_reference": "REM-2026-12",
            "claim_payments": [{"claim_id": "CLM-1", "paid_amount": 180.5}],
        },
    )
    assert rec_resp.status_code == 200
    rec = rec_resp.json()["fhir_payment_reconciliation"]
    assert rec["resourceType"] == "PaymentReconciliation"
    assert rec["paymentAmount"]["value"] == 180.5
