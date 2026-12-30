"""Access, wrong figures, and a receipt chain that never forks."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import app, storage
from app.storage import ChainMoved, EtaStorage

KEY = {"X-API-Key": "test-service-key"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "db_path", str(tmp_path / "eta.db"))
    storage._init_schema()
    return TestClient(app, headers=KEY)


@pytest.mark.parametrize("path,method", [(r.path, m) for r in app.routes if r.path.startswith("/api/") for m in r.methods if m != "HEAD"])
def test_every_endpoint_needs_the_key(path, method, client, monkeypatch):
    assert TestClient(app).request(method, path).status_code == 401
    monkeypatch.delenv("NEXUS_SERVICE_API_KEY")
    assert client.request(method, path).status_code == 503


def test_tenant_is_required(client):
    assert client.get("/api/v1/eta/status").status_code == 422
    assert client.post("/api/v1/eta/receipts/retry").status_code == 422


def test_chain_does_not_fork_across_processes(client):
    second = EtaStorage(storage.db_path)  # its own lock, like another worker process

    def add(n):
        db = (storage, second)[n % 2]
        while True:
            previous = db.get_last_uuid("POS", "a", "sandbox")
            try:
                return db.add(f"u{n}", f"R-{n}", "POS", previous, "", {}, "a", "sandbox")
            except ChainMoved:
                continue

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(add, range(20)))
    with storage._connect() as conn:
        rows = conn.execute("SELECT uuid, previous_uuid FROM eta_receipts ORDER BY rowid").fetchall()
    assert len(rows) == 20
    assert [r["previous_uuid"] for r in rows] == ["", *[r["uuid"] for r in rows[:-1]]]


@pytest.mark.parametrize("change", [{"qty": "nan"}, {"unit_price": "inf"}, {"qty": -1}, {"vat_rate": 14}])
def test_b2b_lines_with_wrong_figures(change, client):
    body = {
        "tenant_id": "a", "invoice_number": "S-1", "issued_at": "2026-01-01T00:00:00Z", "issuer_rin": "1", "issuer_name": "A",
        "receiver_rin": "2", "receiver_name": "B", "items": [{"item_code": "EG-1", "qty": 1, "unit_price": 5, "vat_rate": 0.14, **change}],
    }
    assert client.post("/api/v1/eta/invoices/submit", json=body).status_code == 422


def test_nothing_pretends_to_be_reported_outside_test_mode(client, monkeypatch):
    monkeypatch.setenv("ETA_MODE", "live")
    body = {"tenant_id": "a", "pharmacy_gln": "1", "event_type": "dispense", "packs": [{}]}
    assert client.post("/api/v1/eda/eptts/events", json=body).status_code == 503
