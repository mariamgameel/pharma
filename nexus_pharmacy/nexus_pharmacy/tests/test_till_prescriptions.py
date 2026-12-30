import base64
import unittest

from nexus_pharmacy.api.prescriptions import allocate_dispensed, decode_scan, fill_status


class TestTillPrescriptions(unittest.TestCase):
    def lines(self):
        return [
            {"item_code": "AUG", "generic": "amox", "qty": 2, "dispensed_qty": 0},
            {"item_code": "PAN", "generic": "para", "qty": 1, "dispensed_qty": 0},
        ]

    def test_substitute_counts_against_the_prescribed_line(self):
        rows = allocate_dispensed(self.lines(), "HIB", "amox", 1)
        self.assertEqual(rows[0]["dispensed_qty"], 1)
        self.assertEqual(fill_status(rows), "Partially Filled")
        allocate_dispensed(rows, "AUG", "amox", 1)
        allocate_dispensed(rows, "PAN", "para", 1)
        self.assertEqual(fill_status(rows), "Filled")

    def test_return_gives_quantity_back_but_never_below_zero(self):
        rows = allocate_dispensed(self.lines(), "AUG", "amox", 2)
        allocate_dispensed(rows, "AUG", "amox", -5)
        self.assertEqual(rows[0]["dispensed_qty"], 0)
        self.assertEqual(fill_status(rows), "New")

    def test_item_not_on_prescription_changes_nothing(self):
        self.assertEqual(allocate_dispensed(self.lines(), "X", None, 3), self.lines())

    def test_scan_content_must_match_its_type(self):
        url = lambda mime, raw: f"data:{mime};base64,{base64.b64encode(raw).decode()}"
        self.assertEqual(decode_scan(url("application/pdf", b"%PDF-1.7"))[1], "pdf")
        for bad in (url("image/png", b"<script>"), url("text/html", b"<html>"), "nonsense"):
            with self.assertRaises(ValueError):
                decode_scan(bad)
