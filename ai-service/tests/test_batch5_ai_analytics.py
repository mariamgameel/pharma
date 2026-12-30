import os
from fastapi.testclient import TestClient
from app.main import app
from app.predictions import ramadan_eid_seasonality_factor

TEST_API_KEY = "test-ai-service-key"
os.environ.setdefault("NEXUS_SERVICE_API_KEY", TEST_API_KEY)
os.environ.setdefault("AI_PSEUDONYM_SALT", "test-ai-pseudonym-salt")
client = TestClient(app, headers={"X-API-Key": os.environ["NEXUS_SERVICE_API_KEY"]})


def test_customer_360_cohorts_winback_price_watch_and_sales_anomalies():
    c360 = client.post(
        "/api/v1/ai/customers/360",
        json={
            "tenant_id": "demo",
            "customer_id": "CUST-42",
            "orders": [
                {"total": 200, "insurer_share": 100, "categories": ["OTC"], "payment_method": "Card", "branch": "Cairo", "channel": "POS", "hour": 19},
                {"total": 100, "insurer_share": 0, "categories": ["OTC", "Cosmetics"], "payment_method": "Cash", "branch": "Cairo", "channel": "POS", "hour": 19},
            ],
        },
    )
    assert c360.status_code == 200
    assert c360.json()["visit_count"] == 2
    assert c360.json()["best_send_hour"] == 19

    cohorts = client.post(
        "/api/v1/ai/customers/cohorts",
        json={
            "customer_months": [
                {"customer_token": "A", "first_month": "2026-01", "active_month": "2026-01"},
                {"customer_token": "A", "first_month": "2026-01", "active_month": "2026-02"},
                {"customer_token": "B", "first_month": "2026-01", "active_month": "2026-01"},
            ]
        },
    )
    assert cohorts.status_code == 200
    assert cohorts.json()["cohorts"][0]["retention_pct"]["m1"] == 50.0

    winback = client.post(
        "/api/v1/ai/alerts/winback",
        json={
            "country_pack": "Egypt",
            "customers": [{"customer_token": "T1", "consent_marketing": True, "churn_risk_60d": 0.8, "purchase_hours": [20, 20, 14]}],
        },
    )
    assert winback.status_code == 200
    assert winback.json()["offers"][0]["best_send_hour"] == 20

    pw = client.post(
        "/api/v1/ai/alerts/price-watch",
        json={"price_pairs": [{"item_code": "AUG-1G", "supplier": "Ibnsina", "last_purchase_price": 80, "current_supplier_price": 96}]},
    )
    assert pw.status_code == 200
    assert pw.json()["alerts"][0]["change_pct"] == 20.0

    sa = client.post(
        "/api/v1/ai/anomalies/sales",
        json={
            "daily_revenues": [
                {"date": "2026-12-01", "branch": "Cairo", "revenue": 1000},
                {"date": "2026-12-02", "branch": "Cairo", "revenue": 1020},
                {"date": "2026-12-03", "branch": "Cairo", "revenue": 990},
                {"date": "2026-12-04", "branch": "Cairo", "revenue": 1010},
                {"date": "2026-12-05", "branch": "Cairo", "revenue": 4500},
            ]
        },
    )
    assert sa.status_code == 200
    assert sa.json()["anomalies"][0]["direction"] == "spike"

    assert ramadan_eid_seasonality_factor(12, is_ramadan_or_eid=True) > 1.4
