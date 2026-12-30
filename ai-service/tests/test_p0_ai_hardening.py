"""Regression tests for AI Arabic guardrail (no tatweel), Saudi PDPL aliases, basket lift, and N=3 cashier anomaly."""

from __future__ import annotations

import os
import unittest

from fastapi.testclient import TestClient

from app.main import app

TEST_API_KEY = "test-ai-service-key"


class TestAiP0Hardening(unittest.TestCase):
    def setUp(self):
        os.environ["NEXUS_SERVICE_API_KEY"] = TEST_API_KEY
        os.environ["AI_PSEUDONYM_SALT"] = "test-ai-pseudonym-salt"
        self.client = TestClient(app, headers={"X-API-Key": TEST_API_KEY})

    def test_arabic_medical_without_tatweel_blocked_and_prescribed_analytics_allowed(self):
        r1 = self.client.post(
            "/api/v1/ai/assistant/ask",
            json={"tenant_id": "t1", "question": "أفضل مضاد حيوي للبرد"},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertFalse(r1.json()["allowed"])

        r2 = self.client.post(
            "/api/v1/ai/assistant/ask",
            json={"tenant_id": "t1", "question": "Top prescribed items last month"},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["allowed"])

    def test_saudi_aliases_block_health_marketing(self):
        for alias in ("KSA", "SA", "Saudi Arabia"):
            r = self.client.post(
                "/api/v1/ai/customers/segments",
                json={
                    "tenant_id": "t1",
                    "country_pack": alias,
                    "customers": [{"customer_id": "C1", "consent_ai_health_segments": True, "chronic_rx_repeat_count": 4}],
                },
            )
            self.assertFalse(r.json()["customers"][0]["health_marketing_allowed"])

    def test_basket_lift_and_n3_cashier_anomaly(self):
        b = self.client.post(
            "/api/v1/ai/basket/bundles",
            json={"baskets": [["A", "B"], ["A", "B"], ["C", "D"]], "min_support_count": 2},
        ).json()["bundles"]
        self.assertEqual(len(b), 1)
        self.assertIn("lift", b[0])
        self.assertGreater(b[0]["lift"], 1.0)

        a = self.client.post(
            "/api/v1/ai/anomalies/cashiers",
            json={
                "shifts": [
                    {"shift_id": "S1", "cashier": "c1", "void_and_discount_total": 10},
                    {"shift_id": "S2", "cashier": "c2", "void_and_discount_total": 12},
                    {"shift_id": "S3", "cashier": "c3", "void_and_discount_total": 500},
                ]
            },
        ).json()["anomalies"]
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]["shift_id"], "S3")


if __name__ == "__main__":
    unittest.main()
