"""Unit tests for Code-Level SRS Gaps (Batches 1-4): CAT-06 mapping, BR-04 central allocation, INS-01 formulary, INS-05/REP-05 ageing, ROLE-01 flags."""

from __future__ import annotations

from datetime import date

from nexus_pharmacy.api.catalog_import import parse_mapped_catalog_rows
from nexus_pharmacy.api.insurance import evaluate_formulary_coverage, export_egypt_tpa_batch_html
from nexus_pharmacy.api.security import PHARMACY_PERMISSION_CATALOG, parse_flag_set
from nexus_pharmacy.api.transfers import compute_central_warehouse_allocation
from nexus_pharmacy.nexus_pharmacy.report.insurance_receivables_ageing.insurance_receivables_ageing import (
    compute_insurer_ageing_and_rejections,
)


def test_cat06_column_mapping():
    raw_rows = [{"SKU": "EG-AUG-1G", "DrugName": "Augmentin 1g", "Price": "125.5", "Rx": "yes"}]
    mapped = parse_mapped_catalog_rows(
        raw_rows,
        {"SKU": "item_code", "DrugName": "brand_name_en", "Price": "regulated_price", "Rx": "is_rx_only"},
    )
    assert len(mapped) == 1
    assert mapped[0].item_code == "EG-AUG-1G"
    assert mapped[0].regulated_price == 125.5
    assert mapped[0].is_rx_only is True


def test_br04_central_warehouse_consolidation():
    plan = compute_central_warehouse_allocation(
        {
            "Branch Cairo": [{"item_code": "ITEM-1", "suggested_qty": 10}, {"item_code": "ITEM-2", "suggested_qty": 5}],
            "Branch Giza": [{"item_code": "ITEM-1", "suggested_qty": 15}],
        }
    )
    by_code = {r["item_code"]: r["qty"] for r in plan["consolidated_po_lines"]}
    assert by_code == {"ITEM-1": 25.0, "ITEM-2": 5.0}
    assert len(plan["branch_allocations"]) == 3


def test_ins01_formulary_ins04_pdf_html_and_rep05_ageing():
    formulary = [
        {"item_code": "COSM-1", "covered": 0, "copay_override_pct": None, "requires_prior_auth": 0},
        {"item_code": "BIO-1", "covered": 1, "copay_override_pct": 10, "requires_prior_auth": 1},
    ]
    assert evaluate_formulary_coverage("COSM-1", formulary, 20.0) == {"covered": False, "copay_pct": 100.0, "requires_prior_auth": False}
    assert evaluate_formulary_coverage("BIO-1", formulary, 20.0) == {"covered": True, "copay_pct": 10.0, "requires_prior_auth": True}

    html = export_egypt_tpa_batch_html([{"claim_id": "CLM-1", "insurer": "AXA", "insurer_share": 80.0, "patient_share": 20.0, "gross_amount": 100.0}])
    assert "AXA" in html and "80.00" in html

    ageing = compute_insurer_ageing_and_rejections(
        [
            {"insurer_name": "AXA", "status": "Submitted", "insurer_share": 100.0, "claim_date": "2026-12-15"},
            {"insurer_name": "AXA", "status": "Rejected", "insurer_share": 200.0, "claim_date": "2026-10-15"},
            {"insurer_name": "AXA", "status": "Paid", "insurer_share": 500.0, "claim_date": "2026-11-01"},
        ],
        as_of=date(2026, 12, 30),
    )
    assert len(ageing) == 1
    assert ageing[0]["bucket_0_30"] == 100.0
    assert ageing[0]["bucket_61_90"] == 200.0
    assert ageing[0]["rejection_rate_pct"] == 33.33


def test_role01_permission_catalog_and_flag_parsing():
    assert "sale.discount.above_limit" in PHARMACY_PERMISSION_CATALOG
    assert parse_flag_set('["cost.view", "customer.phi.view"]') == {"cost.view", "customer.phi.view"}
    assert parse_flag_set("cost.view, ai.analytics.view") == {"cost.view", "ai.analytics.view"}
