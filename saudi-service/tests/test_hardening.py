"""Access, tenant separation, the invoice chain, and patient data at rest."""

import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.main import app, storage
from app.security import unseal
from app.storage import SaudiStorage
from app.zatca import ZATCA_GENESIS_PIH

KEY = {"X-API-Key": "test-service-key"}
ZATCA = "/api/v1/zatca/invoices/submit"
INVOICE = {
    "tenant_id": "a", "invoice_number": "I-1", "branch_code": "B", "seller_name": "S", "seller_vat_no": "300123456700003",
    "net_total": 100, "vat_total": 15, "grand_total": 115,
}
CLAIM = {
    "tenant_id": "a", "claim_ref": "CLM-1", "provider_license": "L", "insurer_id": "BUPA", "patient_national_id": "1012345678",
    "member_card_no": "M-1", "items": [{"item_code": "A", "qty": 1, "unit_price": 50, "insurer_share": 40}],
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "db_path", str(tmp_path / "sa.db"))
    storage._init_schema()
    return TestClient(app, headers=KEY)


def ago(**delta):
    return (datetime.now(timezone.utc) - timedelta(**delta)).isoformat()


@pytest.mark.parametrize("path,method", [(r.path, m) for r in app.routes if r.path.startswith("/api/") for m in r.methods if m != "HEAD"])
def test_every_endpoint_needs_the_key(path, method, client, monkeypatch):
    path = re.sub(r"\{.*?\}", "x", path)
    assert TestClient(app).request(method, path).status_code == 401
    monkeypatch.delenv("NEXUS_SERVICE_API_KEY")
    assert client.request(method, path).status_code == 503


def test_made_up_answers_are_refused_outside_test_mode(client, monkeypatch):
    monkeypatch.setenv("SAUDI_MODE", "production")
    assert client.post(ZATCA, json=INVOICE).status_code == 503


def test_same_invoice_again_and_a_changed_one(client):
    first = client.post(ZATCA, json=INVOICE).json()
    assert client.post(ZATCA, json=INVOICE).json() == first
    assert client.post(ZATCA, json={**INVOICE, "net_total": 200, "vat_total": 30, "grand_total": 230}).status_code == 409
    other = client.post(ZATCA, json={**INVOICE, "tenant_id": "b"}).json()
    assert (other["icv"], other["previous_invoice_hash"]) == (1, ZATCA_GENESIS_PIH)


@pytest.mark.parametrize(
    "change",
    [
        {"grand_total": 1}, {"net_total": -100, "vat_total": -15, "grand_total": -115}, {"seller_vat_no": ""}, {"seller_vat_no": "123"},
        {"issued_at": "yesterday"}, {"issued_at": ago(hours=-3)}, {"issued_at": ago(hours=25)}, {"items": [{"line_total": 1}]},
        {"is_credit_note": True},
    ],
)
def test_wrong_invoices_are_refused_and_take_no_number(change, client):
    assert client.post(ZATCA, json={**INVOICE, **change}).status_code == 422
    assert client.post(ZATCA, json=INVOICE).json()["icv"] == 1


def test_credit_note(client):
    xml = client.post(ZATCA, json={**INVOICE, "is_credit_note": True, "original_invoice": "I-0"}).json()["ubl_xml"]
    assert ">381<" in xml and "BillingReference" in xml and "I-0" in xml


def test_chain_does_not_fork_across_processes(client):
    second = SaudiStorage(storage.db_path)  # its own lock, like another worker process

    def add(n):
        return (storage, second)[n % 2].add_zatca_invoice(
            "a", "B", f"N-{n}", "h",
            lambda icv, pih: {
                "invoice_uuid": f"u{n}", "icv": icv, "invoice_hash_b64": f"hash-{n}", "previous_invoice_hash": pih, "qr_code_b64": "",
                "status": "s", "ubl_xml": "",
            },
        )

    with ThreadPoolExecutor(8) as pool:
        rows = sorted(pool.map(add, range(40)), key=lambda r: r["icv"])
    assert [r["icv"] for r in rows] == list(range(1, 41))
    assert all(b["previous_invoice_hash"] == a["invoice_hash_b64"] for a, b in zip(rows, rows[1:]))


def test_claims_are_encrypted_not_approved_and_sent_once(client, monkeypatch):
    first = client.post("/api/v1/nphies/claims", json=CLAIM).json()
    assert first["status"] == "received_sandbox" and first["approval_no"] is None
    assert client.post("/api/v1/nphies/claims", json=CLAIM).json()["claim_id"] == first["claim_id"]
    monkeypatch.delenv("SAUDI_PHI_ENCRYPTION_KEY")
    client.post("/api/v1/nphies/claims", json={**CLAIM, "claim_ref": "CLM-2"})
    with sqlite3.connect(storage.db_path) as conn:
        stored = [r[0] for r in conn.execute("SELECT payload_json FROM nphies_claims ORDER BY created_at")]
    conn.close()
    assert all("1012345678" not in text for text in stored) and stored[1] == "not_stored"
    monkeypatch.setenv("SAUDI_PHI_ENCRYPTION_KEY", "test-phi-key")
    assert unseal(stored[0])["patient"]["identifier"]["value"] == "1012345678"
    url = f"/api/v1/nphies/claims/{first['claim_id']}/status"
    assert client.get(url, params={"tenant_id": "a"}).json()["status"] == "received_sandbox"
    assert client.get(url, params={"tenant_id": "b"}).status_code == 404


def test_eligibility_is_never_made_up(client):
    body = {k: CLAIM[k] for k in ("tenant_id", "provider_license", "insurer_id", "patient_national_id", "member_card_no")}
    assert client.post("/api/v1/nphies/eligibility", json={**body, "policy_number": "P"}).json()["eligible"] is None


def test_lists_that_used_to_crash(client):
    notice = {"tenant_id": "a", "item_code": "X", "sfda_code": "S", "expected_interruption_date": "2099-01-01", "reason": "r"}
    assert client.post("/api/v1/sfda/shortage-notices", json=notice).status_code == 200
    assert client.get("/api/v1/sfda/shortage-notices", params={"tenant_id": "a"}).json()["notices"][0]["compliant"] is True
    assert client.get("/api/v1/sfda/shortage-notices", params={"tenant_id": "b"}).json()["notices"] == []
    assert client.get("/api/v1/sfda/rsd/reconciliation", params={"tenant_id": "a"}).json()["total_rsd_events"] == 0


def test_csr_settings_can_not_be_added(client):
    csr = {"org_name": "Org\ncsr.country.name=XX", "vat_no": "300123456700003", "branch_name": "B", "serial_number": "1"}
    assert client.post("/api/v1/zatca/onboarding/csr", json=csr).status_code == 422
