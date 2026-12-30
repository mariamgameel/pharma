"""Tests for the new Phase 0-4 wrapper endpoints and Desk artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from nexus_pharmacy.api import accounting_export, catalog_import, insurance, loyalty_family, security


def test_apply_price_update_batch_is_not_publicly_whitelisted():
    # Phase 0 security fix: price updates must go through till_catalog.apply_till_prices (PIN-checked)
    assert not hasattr(catalog_import.apply_price_update_batch, "__wrapped__")


def test_insurance_helpers_still_work_after_wrapper_refactor():
    split = insurance.calculate_insurance_line_split(500.0, copay_pct=20.0, max_copay_cap=80.0)
    assert split == {"patient_share": 80.0, "insurer_share": 420.0}

    csv_text = insurance.export_egypt_tpa_batch_csv(
        [{"claim_id": "CLM-1", "insurer": "AXA", "insurer_share": 420.0, "status": "Submitted"}]
    )
    assert "CLM-1" in csv_text and "AXA" in csv_text

    resub = insurance.prepare_claim_resubmission({"status": "Rejected", "resubmission_count": 0}, "Fixed card #", 400.0)
    assert resub["status"] == "Resubmitted"
    assert resub["resubmission_count"] == 1
    assert resub["insurer_share"] == 400.0


def test_accounting_export_and_loyalty_helpers():
    csv_out = accounting_export.export_accounting_journals(
        [{"posting_date": "2026-12-30", "voucher_no": "POS-1", "account": "Cash", "debit": 100, "credit": 0}],
        target_system="daftra",
    )
    assert "Entry Date,Journal Number" in csv_out
    assert "POS-1" in csv_out

    pts = loyalty_family.calculate_loyalty_points([{"net_amount": 100, "category": "Cosmetics"}])
    assert pts["points_earned"] == 200.0


def test_transfer_rbac_roles_defined():
    assert {"System Manager", "Pharmacy Owner", "Branch Manager", "Pharmacist"}.issubset(security.STOCK_ROLES)


def test_workspace_pages_and_reports_json_are_valid():
    base = Path(__file__).resolve().parents[1] / "nexus_pharmacy"
    expected_json = [
        base / "workspace" / "nexus_pharmacy" / "nexus_pharmacy.json",
        base / "page" / "reorder_suggestions" / "reorder_suggestions.json",
        base / "page" / "accounting_export" / "accounting_export.json",
        base / "page" / "pharmacy_dashboard" / "pharmacy_dashboard.json",
        base / "report" / "regulated_price_mismatches" / "regulated_price_mismatches.json",
    ]
    for path in expected_json:
        assert path.exists(), f"Missing {path}"
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data.get("module") == "Nexus Pharmacy"
