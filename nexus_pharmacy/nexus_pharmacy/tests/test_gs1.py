"""Standalone unit tests for nexus_pharmacy pure-Python modules (GS1, Security, Expiry Buckets)."""

import unittest
from datetime import date

from nexus_pharmacy.api.gs1 import GS, parse_gs1_datamatrix
from nexus_pharmacy.api.security import hash_pos_pin, verify_pin_hash
from nexus_pharmacy.nexus_pharmacy.report.expiry_dashboard.expiry_dashboard import classify_expiry_bucket


class TestNexusPharmacyPhase1(unittest.TestCase):
    def test_parse_raw_gs1_datamatrix_with_gs_separator(self):
        raw = f"]d201062212345678901727060010LOT45A{GS}21SER987654"
        parsed = parse_gs1_datamatrix(raw)
        self.assertTrue(parsed.is_gs1)
        self.assertEqual(parsed.gtin, "06221234567890")
        self.assertEqual(parsed.expiry_date, "2027-06-30")
        self.assertEqual(parsed.batch_no, "LOT45A")
        self.assertEqual(parsed.serial_no, "SER987654")

    def test_parse_parenthesized_gs1(self):
        raw = "(01)06220001112223(17)280229(10)B2026(21)SN001"
        parsed = parse_gs1_datamatrix(raw)
        self.assertTrue(parsed.is_gs1)
        self.assertEqual(parsed.gtin, "06220001112223")
        self.assertEqual(parsed.expiry_date, "2028-02-29")
        self.assertEqual(parsed.batch_no, "B2026")
        self.assertEqual(parsed.serial_no, "SN001")

    def test_parse_1d_ean13(self):
        parsed = parse_gs1_datamatrix("6221234567890")
        self.assertFalse(parsed.is_gs1)
        self.assertEqual(parsed.gtin, "6221234567890")
        self.assertIsNone(parsed.batch_no)

    def test_pin_hash_and_verify(self):
        digest = hash_pos_pin("4829", "pharmacist@clinic.eg")
        self.assertTrue(verify_pin_hash("4829", "pharmacist@clinic.eg", digest))
        self.assertFalse(verify_pin_hash("0000", "pharmacist@clinic.eg", digest))

    def test_expiry_buckets(self):
        ref = date(2026, 12, 29)
        self.assertEqual(classify_expiry_bucket(date(2026, 12, 20), ref)[1], "Expired")
        self.assertEqual(classify_expiry_bucket(date(2027, 1, 15), ref)[1], "0-30 Days")
        self.assertEqual(classify_expiry_bucket(date(2027, 2, 15), ref)[1], "31-60 Days")
        self.assertEqual(classify_expiry_bucket(date(2027, 3, 20), ref)[1], "61-90 Days")
        self.assertEqual(classify_expiry_bucket(date(2027, 6, 1), ref)[1], "91-180 Days")
        self.assertEqual(classify_expiry_bucket(date(2028, 1, 1), ref)[1], "> 180 Days")


if __name__ == "__main__":
    unittest.main()
