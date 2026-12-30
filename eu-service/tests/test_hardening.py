"""Access, tenant separation, the archive, and numbers that must never repeat."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import app, storage
from app.storage import EuStorage

KEY = {"X-API-Key": "test-service-key"}
PACK = {"tenant_id": "a", "gtin": "04150123456789", "serial_no": "S1", "batch_no": "B1", "expiry_date": "2099-01-01"}
INVOICE = {
    "tenant_id": "a", "invoice_id": "R-1", "issue_date": "2026-12-30", "seller_name": "S & <b>Co</b>", "seller_vat_id": "DE1",
    "buyer_name": "B", "buyer_leitweg_id": "9", "net_total": 100.0,
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "db_path", str(tmp_path / "eu.db"))
    storage._init_schema()
    return TestClient(app, headers=KEY)


@pytest.mark.parametrize("path", [r.path for r in app.routes if r.path.startswith("/api/")])
def test_every_endpoint_needs_the_key(path, client, monkeypatch):
    method = "GET" if path.endswith("/status") else "POST"
    assert TestClient(app).request(method, path, json={}).status_code == 401
    assert client.request(method, path, headers={"X-API-Key": "wrong"}, json={}).status_code == 401
    monkeypatch.delenv("NEXUS_SERVICE_API_KEY")
    assert client.request(method, path, json={}).status_code == 503


def test_public_health_shows_no_figures(client):
    assert TestClient(app).get("/health").json() == {"status": "ok"}


def test_archive_keeps_tenants_apart_and_never_changes(client):
    url = "/api/v1/eu/xrechnung/generate"
    assert client.post(url, json=INVOICE).status_code == 200
    assert client.post(url, json=INVOICE).status_code == 200  # the same again
    assert client.post(url, json={**INVOICE, "tenant_id": "b", "net_total": 5.0}).status_code == 200
    assert client.post(url, json={**INVOICE, "net_total": 999.0}).status_code == 409
    for tenant in "ab":
        assert client.get("/api/v1/eu/status", params={"tenant_id": tenant}).json()["xrechnung_archived_8y"] == 1
    with sqlite3.connect(storage.db_path) as conn:
        for sql in ("DELETE FROM xrechnung_archive", "UPDATE xrechnung_archive SET xml_content = ''"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql)


def test_old_archive_is_carried_over(tmp_path):
    path = str(tmp_path / "old.db")
    with sqlite3.connect(path) as conn:
        conn.execute(
            """CREATE TABLE xrechnung_archive (invoice_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL DEFAULT 'default',
            direction TEXT NOT NULL, retention_years INTEGER NOT NULL DEFAULT 8, xml_content TEXT NOT NULL, created_at TEXT NOT NULL)"""
        )
        conn.execute("INSERT INTO xrechnung_archive VALUES ('R-9', 't', 'outbound', 8, '<x/>', '2026-01-01')")
    conn.close()
    assert EuStorage(path).summary("t")["xrechnung_archived_8y"] == 1
    assert EuStorage(path).summary("t")["xrechnung_archived_8y"] == 1  # starting twice is fine


def test_xml_is_escaped_and_entities_are_refused(client):
    cii = client.post("/api/v1/eu/zugferd/generate", json=INVOICE).json()["cii_xml"]
    assert "S &amp; &lt;b&gt;Co&lt;/b&gt;" in cii
    parsed = client.post("/api/v1/eu/zugferd/parse", json={"tenant_id": "b", "xml": cii}).json()
    assert (parsed["invoice_id"], parsed["grand_total"]) == ("R-1", 119.0)
    bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]><Invoice>&a;</Invoice>'
    for path in ("xrechnung", "zugferd"):
        assert client.post(f"/api/v1/eu/{path}/parse", json={"tenant_id": "a", "xml": bomb}).status_code == 422
    assert client.post("/api/v1/eu/zugferd/generate", json={**INVOICE, "invoice_id": "../x\n"}).status_code == 422


def test_amounts_have_to_add_up(client):
    assert client.post("/api/v1/eu/xrechnung/generate", json={**INVOICE, "items": [{"line_total": 1}]}).status_code == 422
    assert client.post("/api/v1/eu/tse/sign", json={"tenant_id": "a", "gross_19_eur": 10, "cash_eur": 9}).status_code == 422


def test_tse_numbers_stay_unique_across_processes_and_retries(client):
    second = EuStorage(storage.db_path)  # its own lock, like another worker process

    def sign(n):
        db = (storage, second)[n % 2]
        return db.sign_next("T", "a", f"ref-{n}", lambda tx, sig: {"transaction_number": tx, "signature_counter": sig, "signature_value": "s"})

    with ThreadPoolExecutor(8) as pool:
        numbers = sorted(r["signature_counter"] for r in pool.map(sign, range(40)))
    assert numbers == list(range(1, 41))
    body = {"tenant_id": "a", "transaction_ref": "POS-1", "gross_19_eur": 10, "cash_eur": 10}
    assert client.post("/api/v1/eu/tse/sign", json=body).json() == client.post("/api/v1/eu/tse/sign", json=body).json()


def test_tse_needs_its_secret(client, monkeypatch):
    monkeypatch.delenv("EU_TSE_SIGNING_SECRET")
    assert client.post("/api/v1/eu/tse/sign", json={"tenant_id": "a"}).status_code == 503


def test_fmd_expired_repeat_and_flush(client):
    url = "/api/v1/eu/fmd/decommission"
    assert client.post(url, json={**PACK, "expiry_date": "2020-01-01"}).json()["detail"]["status"] == "expired_stop"
    sale = {**PACK, "transaction_ref": "POS-1", "repository_online": False}
    assert client.post(url, json=sale).status_code == 200
    assert client.post(url, json=sale).json()["status"] == "queued_offline_art29"  # the same sale sent again
    assert client.post("/api/v1/eu/fmd/flush-offline").status_code == 422
    assert client.post("/api/v1/eu/fmd/flush-offline", params={"tenant_id": "b"}).json()["flushed_art29_packs"] == 0
    assert client.post(url, json={**sale, "transaction_ref": "POS-2"}).status_code == 409


def test_datev_cells_and_sides(client):
    entry = {"amount": -5, "belegdatum": "3012", "text": "=HYPERLINK(1)"}
    csv = client.post("/api/v1/eu/datev/export", json={"entries": [entry]}).json()["csv"]
    assert "5,00;H;" in csv and "'=HYPERLINK" in csv
    assert client.post("/api/v1/eu/datev/export", json={"entries": [{"amount": "nan", "belegdatum": "3012"}]}).status_code == 422
