"""Security & business-logic regression tests for ai-service (Phase 0 & Phase 2)."""

from __future__ import annotations

import os
from fastapi.testclient import TestClient

from app.main import app

TEST_API_KEY = "ai-sec-test-key"


def test_health_unauthenticated_and_api_fail_closed(monkeypatch):
    monkeypatch.delenv("NEXUS_SERVICE_API_KEY", raising=False)
    monkeypatch.delenv("NEXUS_ALLOW_UNAUTHENTICATED_DEV", raising=False)
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    r = client.post("/api/v1/ai/assistant/ask", json={"tenant_id": "t1", "question": "top items"})
    assert r.status_code == 503

    monkeypatch.setenv("NEXUS_SERVICE_API_KEY", TEST_API_KEY)
    assert client.post("/api/v1/ai/assistant/ask", json={"tenant_id": "t1", "question": "top items"}).status_code == 401
    assert (
        client.post(
            "/api/v1/ai/assistant/ask",
            json={"tenant_id": "t1", "question": "top items"},
            headers={"X-API-Key": TEST_API_KEY},
        ).status_code
        == 200
    )


def test_pseudonym_salt_fails_closed_when_unset(monkeypatch):
    monkeypatch.setenv("NEXUS_SERVICE_API_KEY", TEST_API_KEY)
    monkeypatch.delenv("AI_PSEUDONYM_SALT", raising=False)
    monkeypatch.delenv("NEXUS_ALLOW_UNAUTHENTICATED_DEV", raising=False)
    client = TestClient(app, headers={"X-API-Key": TEST_API_KEY})

    r = client.post(
        "/api/v1/ai/customers/360",
        json={"tenant_id": "t1", "customer_id": "C-1", "orders": []},
    )
    assert r.status_code == 503


def test_saudi_pdpl_winback_blocks_chronic_and_normalizes_aliases(monkeypatch):
    monkeypatch.setenv("NEXUS_SERVICE_API_KEY", TEST_API_KEY)
    client = TestClient(app, headers={"X-API-Key": TEST_API_KEY})

    for alias in ("KSA", "SA", "Saudi", "Saudi Arabia"):
        r = client.post(
            "/api/v1/ai/alerts/winback",
            json={
                "country_pack": alias,
                "customers": [
                    {
                        "customer_token": "T-CHRONIC",
                        "consent_marketing": True,
                        "churn_risk_60d": 0.9,
                        "chronic_rx_repeat_count": 4,
                    },
                    {
                        "customer_token": "T-HEALTH-SEG",
                        "consent_marketing": True,
                        "churn_risk_60d": 0.85,
                        "segments": ["Chronic category buyers"],
                    },
                    {
                        "customer_token": "T-OTC",
                        "consent_marketing": True,
                        "churn_risk_60d": 0.8,
                        "chronic_rx_repeat_count": 0,
                    },
                ],
            },
        )
        assert r.status_code == 200
        offers = r.json()["offers"]
        assert len(offers) == 1
        assert offers[0]["customer_token"] == "T-OTC"
        assert "OTC & Skincare" in offers[0]["suggested_offer"]


def test_basket_bounds_and_invalid_value_returns_422(monkeypatch):
    monkeypatch.setenv("NEXUS_SERVICE_API_KEY", TEST_API_KEY)
    client = TestClient(app, headers={"X-API-Key": TEST_API_KEY})

    # Exceeding max items per basket (> 100) rejected by Pydantic (422)
    r = client.post(
        "/api/v1/ai/basket/bundles",
        json={"baskets": [[f"ITEM-{i}" for i in range(105)]], "min_support_count": 1},
    )
    assert r.status_code == 422

    # Invalid ISO date in refills-due raises ValueError -> 422
    monkeypatch.setenv("AI_PSEUDONYM_SALT", "salt")
    r2 = client.post(
        "/api/v1/ai/alerts/refills-due",
        json={
            "tenant_id": "t1",
            "customers": [
                {
                    "customer_id": "C1",
                    "consent_refill_reminders": True,
                    "chronic_purchase_dates": ["not-a-date", "2026-01-01"],
                }
            ],
        },
    )
    assert r2.status_code == 422
