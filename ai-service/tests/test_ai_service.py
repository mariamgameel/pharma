"""Unit & FastAPI HTTP integration tests for AI Analytics Premium Tier (SRS §6)."""

import os
import unittest

from fastapi.testclient import TestClient

from app.main import app

TEST_API_KEY = "test-ai-service-key"


class TestAiAnalyticsService(unittest.TestCase):
    def setUp(self):
        os.environ["NEXUS_SERVICE_API_KEY"] = TEST_API_KEY
        os.environ["AI_PSEUDONYM_SALT"] = "test-ai-pseudonym-salt"
        self.client = TestClient(app, headers={"X-API-Key": TEST_API_KEY})

    def test_demand_forecast_and_reorder_with_guardrails(self):
        resp = self.client.post(
            "/api/v1/ai/forecast/demand",
            json={
                "tenant_id": "T-EG-1",
                "item_code": "EG-PANADOL-500",
                "branch": "Branch-2",
                "daily_sales": [4, 5, 6, 5, 4, 7, 5, 6, 5, 4],
                "current_stock": 12,
                "horizon_days": 14,
                "seasonality_multiplier": 1.2,
                "lead_time_days": 3,
                "pack_size": 1,
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("rule_based_moving_average", body["forecast"]["method"])
        self.assertEqual(len(body["forecast"]["confidence_range"]), 2)
        self.assertTrue(body["reorder_suggestion"]["requires_human_approval"])
        self.assertGreater(body["reorder_suggestion"]["suggested_packs"], 0)

    def test_consent_gated_segments_and_saudi_pdpl(self):
        resp = self.client.post(
            "/api/v1/ai/customers/segments",
            json={
                "tenant_id": "KSA-CHAIN-1",
                "country_pack": "Saudi Arabia",
                "top_10_spend_threshold": 5000,
                "customers": [
                    {
                        "customer_id": "C-100",
                        "recency_days": 10,
                        "visits_12m": 12,
                        "spend_12m": 8000,
                        "usual_interval_days": 30,
                        "chronic_rx_repeat_count": 4,
                        "consent_ai_health_segments": True,
                        "chronic_purchase_dates": ["2026-10-01", "2026-11-01", "2026-12-01"],
                    },
                    {
                        "customer_id": "C-200",
                        "recency_days": 70,
                        "visits_12m": 4,
                        "spend_12m": 1200,
                        "usual_interval_days": 30,
                        "chronic_rx_repeat_count": 4,
                        "consent_ai_health_segments": False,
                    },
                ],
            },
        )
        self.assertEqual(resp.status_code, 200)
        c1, c2 = resp.json()["customers"]
        # Pseudonymized token used (no raw customer_id exposed as token)
        self.assertTrue(c1["customer_token"].startswith("CUST-"))
        self.assertIn("Regular refill buyers", c1["segments"])
        # Saudi PDPL blocks health marketing even with consent!
        self.assertFalse(c1["health_marketing_allowed"])
        self.assertIsNotNone(c1["next_refill"])
        # C-200 lacks health consent -> excluded from sensitive segments
        self.assertTrue(c2["sensitive_excluded_for_no_consent"])
        self.assertNotIn("Regular refill buyers", c2["segments"])
        self.assertIsNone(c2["next_refill"])

    def test_expiry_transfer_bundles_and_cashier_anomalies(self):
        exp = self.client.post(
            "/api/v1/ai/alerts/expiry-risk",
            json={
                "item_code": "EG-AUG-1G",
                "source_branch": "Branch-1",
                "batch_qty": 80,
                "unit_cost": 100.0,
                "days_until_expiry": 40,
                "source_daily_velocity": 0.5,
                "peer_branch_velocities": {"Branch-1": 0.5, "Branch-3": 2.0},
            },
        ).json()["alert"]
        self.assertEqual(exp["recommended_transfer_branch"], "Branch-3")
        self.assertEqual(exp["at_risk_units"], 60.0)
        self.assertEqual(exp["velocity_multiplier"], 4.0)

        bundles = self.client.post(
            "/api/v1/ai/basket/bundles",
            json={"baskets": [["Panadol", "VitaminC"], ["Panadol", "VitaminC", "Zinc"], ["Panadol", "VitaminC"]]},
        ).json()["bundles"]
        self.assertEqual(bundles[0]["items"], ["Panadol", "VitaminC"])

        anomalies = self.client.post(
            "/api/v1/ai/anomalies/cashiers",
            json={
                "shifts": [
                    {"cashier": "A", "shift_id": "S1", "void_and_discount_total": 50},
                    {"cashier": "B", "shift_id": "S2", "void_and_discount_total": 60},
                    {"cashier": "C", "shift_id": "S3", "void_and_discount_total": 55},
                    {"cashier": "D", "shift_id": "S4", "void_and_discount_total": 45},
                    {"cashier": "E", "shift_id": "S5", "void_and_discount_total": 52},
                    {"cashier": "F", "shift_id": "S6", "void_and_discount_total": 900},
                ]
            },
        ).json()["anomalies"]
        self.assertEqual(len(anomalies), 1)
        self.assertEqual(anomalies[0]["cashier"], "F")

    def test_phase3_bilingual_ai_assistant_and_medical_refusal(self):
        # Safe English analytics query
        ok = self.client.post(
            "/api/v1/ai/assistant/ask",
            json={"tenant_id": "T-EG-1", "question": "What were my top-selling antibiotics last month?", "branch": "Branch-2"},
        ).json()
        self.assertTrue(ok["allowed"])
        self.assertIn("J01%", ok["sql_query"])
        self.assertIn("tenant_id = :tenant_id", ok["sql_query"])
        self.assertFalse(ok["pii_sent_to_llm"])

        # Medical dosing question in Arabic -> MUST refuse (AI-ASK-02)
        refused = self.client.post(
            "/api/v1/ai/assistant/ask",
            json={"tenant_id": "T-EG-1", "question": "ما هي جرعة أوجمنتين لطفل؟"},
        ).json()
        self.assertFalse(refused["allowed"])
        self.assertIsNone(refused["sql_query"])


if __name__ == "__main__":
    unittest.main()
