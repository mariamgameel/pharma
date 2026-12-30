"""Unit tests for Phase 1 Catalog Importer, Dashboard KPIs, Rx Labels, and Reorder Calculations."""

import unittest

from nexus_pharmacy.api.catalog_import import compute_price_diff, parse_eda_catalog_csv
from nexus_pharmacy.api.dashboard import compute_sales_kpis
from nexus_pharmacy.api.labels import render_rx_label_html, render_rx_label_zpl
from nexus_pharmacy.api.transfers import calculate_suggested_reorder_qty


class TestPhase1Additions(unittest.TestCase):
    def test_eda_csv_parse_and_price_diff(self):
        csv_data = (
            "item_code,brand_name_ar,brand_name_en,generic_name,dosage_form,pack_size,gtin,egs_code,registration_no,regulated_price,vat_rate,is_rx_only,controlled_schedule,storage_condition\n"
            "EG-PAN-500,بانادول 500,Panadol 500mg,Paracetamol,Tablet,2 strips,06221234567890,EG-100001,EDA-111,62.0,0,0,None,Room Temperature (15-25C)\n"
            "EG-NEW-001,دواء جديد,New Med 10mg,Cetirizine,Tablet,1 strip,06221234567999,EG-100099,EDA-222,45.0,0,1,None,Room Temperature (15-25C)\n"
        )
        rows = parse_eda_catalog_csv(csv_data)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].regulated_price, 62.0)
        self.assertTrue(rows[1].is_rx_only)

        diffs = compute_price_diff(rows, {"EG-PAN-500": 50.0})
        self.assertEqual(len(diffs), 2)
        self.assertEqual(diffs[0]["action"], "price_update")
        self.assertEqual(diffs[0]["change_pct"], 24.0)
        self.assertEqual(diffs[1]["action"], "new_item")

    def test_dashboard_sales_kpis(self):
        kpis = compute_sales_kpis(
            today_totals=[120.0, 80.0, 200.0],
            last_week_totals=[160.0, 160.0],
            today_batch_cost=300.0,
        )
        self.assertEqual(kpis["revenue_today"], 400.0)
        self.assertEqual(kpis["vs_last_week_pct"], 25.0)
        self.assertEqual(kpis["invoice_count"], 3)
        self.assertEqual(kpis["gross_profit_today"], 100.0)
        self.assertEqual(kpis["gross_margin_pct"], 25.0)

    def test_rx_label_html_and_zpl(self):
        html_out = render_rx_label_html(
            pharmacy_name="Al-Shifa Pharmacy",
            patient_name="Ahmed Ali",
            drug_name_ar="أوجمنتين 1 جم",
            drug_name_en="Augmentin 1g",
            dose_ar="قرص كل 12 ساعة بعد الأكل",
            dose_en="1 tablet every 12h after meals",
            warnings="Finish full course",
            dispensed_date="2026-12-29",
            pharmacist="Dr. Sara",
        )
        self.assertIn("أوجمنتين 1 جم", html_out)
        self.assertIn("Finish full course", html_out)

        zpl = render_rx_label_zpl("Al-Shifa", "Ahmed Ali", "Augmentin 1g", "1 tab q12h", "After meals", "2026-12-29")
        self.assertTrue(zpl.startswith("^XA"))
        self.assertTrue(zpl.endswith("^XZ"))

    def test_suggested_reorder_qty(self):
        self.assertEqual(calculate_suggested_reorder_qty(current_stock=5, min_level=10, max_level=30), 25.0)
        self.assertEqual(calculate_suggested_reorder_qty(current_stock=5, min_level=10, max_level=30, pending_po_qty=6), 0.0)
        self.assertEqual(calculate_suggested_reorder_qty(current_stock=12, min_level=10, max_level=30), 0.0)


if __name__ == "__main__":
    unittest.main()
