"""The report centre, run against the real table definitions of ERPNext and this app."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from unittest import mock

import pytest

from nexus_pharmacy.api import reports
from nexus_pharmacy.tests.schema_db import AVAILABLE, Db

T = date(2026, 12, 30)


def test_periods_and_schedules():
    assert reports.report_period(None, None, T) == (date(2026, 12, 1), T)
    for bad in (("2026-12-31", "2026-12-01"), ("2020-01-01", "2026-01-01")):
        with pytest.raises(ValueError):
            reports.report_period(*bad, T)
    assert reports.schedule_period("Daily", T) == (T - timedelta(1), T - timedelta(1))
    assert reports.schedule_period("Weekly", T) == (T - timedelta(7), T - timedelta(1))
    assert reports.schedule_period("Monthly", date(2026, 3, 5)) == (date(2026, 2, 1), date(2026, 2, 28))
    assert reports.schedule_due("Daily", None, T) and not reports.schedule_due("Daily", T, T)
    assert reports.schedule_due("Weekly", T - timedelta(7), T) and not reports.schedule_due("Weekly", T - timedelta(6), T)
    assert reports.schedule_due("Monthly", date(2026, 11, 30), T) and not reports.schedule_due("Monthly", date(2026, 12, 1), T)


def test_every_column_is_translated():
    for key, spec in reports.REPORTS.items():
        assert set(spec["columns"]) <= set(reports.COLUMNS), key
        assert all(spec["title"].values()), key


@pytest.fixture(scope="module")
def db():
    if not AVAILABLE:
        pytest.skip("needs the frappe and erpnext source folders")
    d = Db()
    d.add("Item", name="PAN", item_name="Panadol", item_group="Medicines", is_rx_only=0, dosage_form="Tablet", valuation_rate=6, disabled=0)
    d.add("Warehouse", name="Shop", company="C")
    d.add("Warehouse", name="Other", company="C")
    d.add("Batch", name="B1", item="PAN", expiry_date="2027-01-20", disabled=0)
    d.add("Serial and Batch Bundle", name="SB1", docstatus=1, is_cancelled=0, company="C", type_of_transaction="Inward", voucher_type="Purchase Receipt")
    d.add("Serial and Batch Entry", parent="SB1", batch_no="B1", warehouse="Shop", qty=20, incoming_rate=5, stock_value_difference=100)
    for name, ret, sign, cust in (("S1", 0, 1, "Mona"), ("S2", 0, 1, "Ali"), ("R1", 1, -1, "Mona")):
        d.add("POS Invoice", name=name, docstatus=1, company="C", posting_date="2026-12-29", posting_time="14:05:00", branch_warehouse="Shop", till_cashier="Omar",
              customer=cust, is_return=ret, base_net_total=20 * sign, base_total_taxes_and_charges=0, base_grand_total=20 * sign, base_discount_amount=0)
        d.add("POS Invoice Item", parent=name, item_code="PAN", batch_no="B1", qty=2 * sign, stock_qty=2 * sign, price_list_rate=12, rate=10, base_net_amount=20 * sign, warehouse="Shop")
        d.add("Sales Invoice Payment", parent=name, parenttype="POS Invoice", mode_of_payment="Customer Credit" if cust == "Ali" else "Cash", base_amount=20 * sign)
    d.add("Journal Entry", name="J1", docstatus=1, company="C", posting_date="2026-12-30", credit_customer="Ali", total_credit=5)
    d.add("Bin", item_code="PAN", warehouse="Shop", actual_qty=20, stock_value=100)
    d.add("Item Reorder", parent="PAN", warehouse="Shop", warehouse_reorder_level=30)
    d.add("Insurance Contract", name="K", insurer_name="MetLife")
    for n, status, again, made in (("C1", "Submitted", 0, "2026-12-29 10:00:00"), ("C2", "Rejected", 0, "2026-11-10 10:00:00"), ("C3", "Paid", 1, "2026-12-28 10:00:00")):
        d.add("Insurance Claim", name=n, company="C", contract="K", status=status, insurer_share=100, resubmission_count=again, creation=made)
    d.add("Purchase Invoice", name="P1", docstatus=1, company="C", supplier="Ibnsina", posting_date="2026-09-01", due_date="2026-09-15", outstanding_amount=70, base_grand_total=90)
    d.add("Stock Entry", name="E1", docstatus=1, company="C", posting_date="2026-12-15", purpose="Material Issue", adjustment_reason_code="Expiry")
    d.add("Stock Entry Detail", parent="E1", item_code="PAN", batch_no="B1", s_warehouse="Shop", transfer_qty=3, amount=15)
    return d


def fetch(db, key, branch=None, start=date(2026, 12, 1)):
    frappe = mock.MagicMock()
    frappe.db.sql.side_effect = db.sql
    utils = mock.MagicMock(getdate=lambda v=None: T)
    with mock.patch.dict(sys.modules, {"frappe": frappe, "frappe.utils": utils}):
        return reports._fetch(key, "C", start, T, branch)


@pytest.mark.parametrize("key", reports.REPORTS)
@pytest.mark.parametrize("branch", [None, "Shop"])
def test_every_report_runs_and_gives_its_columns(db, key, branch):
    data = fetch(db, key, branch)
    sql_columns = {k for r in db.sql(f"{reports.REPORTS[key]['sql']} LIMIT 1", {"company": "C", "from_date": "2020-01-01", "to_date": T, "branch": branch, "today": T}, as_dict=True) for k in r}
    if sql_columns:
        assert set(reports.REPORTS[key]["columns"]) <= sql_columns
    assert len(reports._table(data, "ar")[0]) == len(data["columns"])


def test_figures(db):
    one = lambda key, **k: fetch(db, key, **k)["rows"][0]
    assert one("sales_by_day") == {"day": "2026-12-29", "sales": 3, "revenue": 20, "vat": 0, "total": 20, "average": 6.67}
    assert one("sales_by_hour")["hour"] == 14
    assert one("sales_by_cashier")["cashier"] == "Omar"
    profit = one("profit_by_item")  # 2 units net at 5 each: what the batch cost, not the item's average of 6
    assert (profit["revenue"], profit["cost"], profit["profit"], profit["margin"]) == (20, 10, 10, 50)
    assert one("batch_expiry")["days_left"] == 21
    assert one("low_stock")["min_qty"] == 30
    assert one("customer_credit")["total"] == 15
    ins = one("insurance_ageing")
    assert (ins["d30"], ins["d60"], ins["total"]) == (100, 100, 200)
    assert one("insurance_rejections", start=date(2026, 11, 1))["rejection"] == 66.7
    assert one("supplier_ageing")["d90_plus"] == 70
    assert one("expiry_losses")["value"] == 15 and one("adjustments")["value"] == -15
    assert one("returns")["invoice"] == "R1"
    assert fetch(db, "sales_by_day", branch="Other")["rows"] == []


def test_files_are_safe_to_open(db):
    data = fetch(db, "sales_by_customer")
    data["rows"][0]["customer"] = "=HYPERLINK(1)"
    name, content = reports.report_file(data, "csv", "ar")
    text = content.decode("utf-8-sig")
    assert name == "sales_by_customer-2026-12-01-2026-12-30.csv" and "'=HYPERLINK" in text and "العميل" in text and "الإجمالي" in text
    data["rows"][0]["customer"] = "<script>"
    assert "<script>" not in reports.report_html(data) and "dir='rtl'" in reports.report_html(data, "ar")
    with pytest.raises(ValueError):
        reports.report_file(data, "exe")
