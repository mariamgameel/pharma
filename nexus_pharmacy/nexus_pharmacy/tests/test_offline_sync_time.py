import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

from nexus_pharmacy.api.gs1 import parse_gs1_datamatrix
from nexus_pharmacy.api.pos import apply_till_cash_count, normalize_sale_time, resolve_till_customer


class TestOfflineSync(unittest.TestCase):
    def test_sale_time_is_kept_in_utc(self):
        self.assertEqual(normalize_sale_time("2026-12-28T10:00:00.123Z"), "2026-12-28T10:00:00Z")
        self.assertEqual(normalize_sale_time("2026-12-28T12:00:00+02:00"), "2026-12-28T10:00:00Z")
        self.assertIsNone(normalize_sale_time(None))
        self.assertIsNone(normalize_sale_time("not a date"))

    def test_future_till_clock_is_capped_at_now(self):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.assertLessEqual(normalize_sale_time("2999-01-01T00:00:00Z")[:16], now[:16])

    def test_gs1_skips_other_identifiers(self):
        p = parse_gs1_datamatrix("0106221234567890112601011728063010PAN-28\x1d3012\x1d21S9")
        self.assertEqual((p.gtin, p.expiry_date, p.batch_no, p.serial_no), ("06221234567890", "2028-06-30", "PAN-28", "S9"))

    def test_till_customer_is_matched_by_phone_not_name(self):
        fake = MagicMock()
        with patch.dict("sys.modules", {"frappe": fake}):
            self.assertEqual(resolve_till_customer("Walk-in Customer", None), "Walk-in Customer")
            fake.db.get_value.side_effect = ["Mona Hassan"]
            self.assertEqual(resolve_till_customer("Mona", "010"), "Mona Hassan")
            # Same name, different phone: a different person.
            fake.db.get_value.side_effect = [None, {"name": "Mona", "mobile_no": "011"}]
            fake.get_doc.return_value.name = "Mona - 1"
            self.assertEqual(resolve_till_customer("Mona", "010"), "Mona - 1")

    def test_only_cash_can_be_over_or_short(self):
        rows = apply_till_cash_count(
            [{"mode_of_payment": "Card", "expected_amount": 50}, {"mode_of_payment": "Cash", "expected_amount": 36}], 1000, 1036, 1030
        )
        by_mode = {r["mode_of_payment"]: r for r in rows}
        self.assertEqual(by_mode["Card"]["difference"], 0)
        self.assertEqual(by_mode["Cash"]["difference"], -6)
        self.assertEqual(by_mode["Cash"]["opening_amount"], 1000)


if __name__ == "__main__":
    unittest.main()
