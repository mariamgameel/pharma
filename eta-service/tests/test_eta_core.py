"""Unit tests for Egypt ETA e-Receipt canonical UUID, 24h window, SQLite hash chain, and sandbox adapter."""

import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from app.eta_client import EtaHttpClient
from app.eta_core import build_eta_receipt_document, check_24h_submission_window
from app.storage import EtaStorage

SELLER = {"rin": "123456789", "name": "Al-Shifa Pharmacy", "activity_code": "4772", "branch_code": "0", "governorate": "Cairo", "city": "Cairo", "street": "Main", "building": "1"}


class TestEtaCore(unittest.TestCase):
    def test_generate_uuid_and_qr_within_24h(self):
        now = datetime.now(timezone.utc)
        payload = {
            "receipt_number": "POS-INV-0001",
            "issued_at": now.isoformat(),
            "seller": SELLER,
            "device": {"serial": "POS-EG-01"},
            "currency": "EGP",
            "total_amount": 54.0,
            "items": [
                {
                    "item_code": "EG-PANADOL-500",
                    "tax_code": "EG-100001-PAN500",
                    "description": "Panadol Advance 500mg",
                    "qty": 1,
                    "gross": 54.0,
                    "net": 54.0,
                }
            ],
        }
        res = build_eta_receipt_document(payload, previous_uuid="", preprod=True)
        self.assertTrue(check_24h_submission_window(res.issued_at)[0])
        self.assertEqual(len(res.uuid), 64)
        self.assertIn(res.uuid, res.qr_url)

    def test_reject_after_24h_window(self):
        old_time = datetime.now(timezone.utc) - timedelta(hours=26)
        ok, age = check_24h_submission_window(old_time)
        self.assertFalse(ok)
        self.assertGreater(age, 24.0)

    def test_sqlite_uuid_chain_and_sandbox_client(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_file = os.path.join(tmp, "test_eta.db")
            store = EtaStorage(db_file)
            client = EtaHttpClient(mode="sandbox")
            self.assertEqual(store.get_last_uuid("POS-EG-01", "default", "sandbox"), "")

            def receipt(number, previous):
                item = {"item_code": "A", "tax_code": "EG-123456789-A", "qty": 1, "gross": 10, "net": 10}
                built = build_eta_receipt_document(
                    {"receipt_number": number, "issued_at": datetime.now(timezone.utc).isoformat(), "seller": SELLER, "device": {"serial": "S"}, "total_amount": 10, "items": [item]},
                    previous_uuid=previous,
                )
                store.add(built.uuid, number, "POS-EG-01", previous, built.qr_url, built.document, "default", "sandbox")
                return built

            r1 = receipt("R-1", "")
            store.set_status(r1.uuid, client.submit(r1.document, {})["status"])

            # Second receipt must chain off first receipt's UUID
            prev = store.get_last_uuid("POS-EG-01", "default", "sandbox")
            self.assertEqual(prev, r1.uuid)
            r2 = receipt("R-2", prev)
            store.set_status(r2.uuid, "retry", "Network timeout")

            summary = store.get_health_summary("default")
            self.assertEqual(summary["accepted_receipts"], 1)
            self.assertEqual(summary["failed_receipts"], 1)


if __name__ == "__main__":
    unittest.main()
