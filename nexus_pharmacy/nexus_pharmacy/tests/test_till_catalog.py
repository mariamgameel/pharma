import unittest
from datetime import date

from nexus_pharmacy.api.till_catalog import ingredient_signature, pick_price

TODAY = date(2026, 12, 29)


class TestTillCatalog(unittest.TestCase):
    def test_only_complete_equal_medicines_match(self):
        amox = [("Amoxicillin", 875, "mg"), ("Clavulanic", 125, "mg")]
        a = ingredient_signature("A", "Tablet", amox, None)
        self.assertEqual(a, ingredient_signature("B", "tablet", amox[::-1], "x"))
        self.assertNotEqual(a, ingredient_signature("B", "Syrup", amox, None))
        self.assertEqual(ingredient_signature("A", "Tablet", [], "Paracetamol  500mg"), ingredient_signature("B", "Tablet", [], "paracetamol 500MG"))

    def test_incomplete_medicines_match_nothing(self):
        for args in (("Tablet", [], "Paracetamol"), (None, [], "Paracetamol 500mg"), ("Tablet", [("Paracetamol", 0, "mg")], "Paracetamol 500mg")):
            self.assertNotEqual(ingredient_signature("A", *args), ingredient_signature("B", *args))

    def test_price_in_force_today(self):
        rows = [
            {"price_list_rate": 10, "valid_from": date(2026, 1, 1)},
            {"price_list_rate": 12, "valid_from": date(2026, 12, 1)},
            {"price_list_rate": 99, "valid_from": date(2027, 1, 1)},
            {"price_list_rate": 5, "valid_from": date(2026, 12, 20), "valid_upto": date(2026, 12, 25)},
        ]
        self.assertEqual(pick_price(rows, "Nos", {}, TODAY), 12)
        self.assertIsNone(pick_price([], "Nos", {}, TODAY))

    def test_box_price_becomes_unit_price(self):
        rows = [{"price_list_rate": 60, "uom": "Box"}]
        self.assertEqual(pick_price(rows, "Nos", {"Box": 3}, TODAY), 20)
        self.assertIsNone(pick_price(rows, "Nos", {}, TODAY))
