"""Executive Home Dashboard & Owner Mobile View APIs (SRS §4.13, BR-05, REP-01..04)."""

from __future__ import annotations

from datetime import date, timedelta


def compute_sales_kpis(
    today_totals: list[float],
    last_week_totals: list[float],
    today_batch_cost: float,
) -> dict:
    """Pure-Python KPI calculator for Sales Today vs Same Day Last Week & Batch Gross Profit."""
    revenue_today = round(sum(today_totals), 2)
    revenue_last_week = round(sum(last_week_totals), 2)
    invoice_count = len(today_totals)
    avg_basket = round(revenue_today / invoice_count, 2) if invoice_count else 0.0
    vs_last_week_pct = (
        round(((revenue_today - revenue_last_week) / revenue_last_week) * 100, 2)
        if revenue_last_week > 0
        else (100.0 if revenue_today > 0 else 0.0)
    )
    gross_profit = round(revenue_today - today_batch_cost, 2)
    margin_pct = round((gross_profit / revenue_today) * 100, 2) if revenue_today > 0 else 0.0
    return {
        "revenue_today": revenue_today,
        "revenue_last_week": revenue_last_week,
        "vs_last_week_pct": vs_last_week_pct,
        "invoice_count": invoice_count,
        "average_basket": avg_basket,
        "gross_profit_today": gross_profit,
        "gross_margin_pct": margin_pct,
    }


def _total(company: str, key: str, field: str, start: date, end: date, branch: str | None) -> float:
    from nexus_pharmacy.api.reports import _fetch

    return float(_fetch(key, company, start, end, branch)["totals"].get(field) or 0)


def get_home_dashboard(
    company: str, branch_warehouse: str | None = None, as_of_date: str | None = None, from_date: str | None = None, to_date: str | None = None
) -> dict:
    """Every widget of the owner's home screen for one branch or all, over any period (SRS §4.13, BR-05).

    Each figure comes from the report of the same name, so opening the report shows exactly what is behind it.
    """
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.reports import _fetch, report_period
    from nexus_pharmacy.api.security import ACCOUNTING_ROLES, assert_branch, permitted_values, require_role

    person = require_role(ACCOUNTING_ROLES)
    branch = assert_branch(person, company, branch_warehouse or None)
    today = getdate() or date.today()
    try:
        start, end = report_period(from_date or as_of_date or str(today), to_date or as_of_date or str(today), today)
    except ValueError as exc:
        frappe.throw(str(exc))
        return {}
    # The same weekdays before: one week back for a day, as many whole weeks as needed for longer.
    back = timedelta(days=7 * (((end - start).days // 7) + 1))
    fetch = lambda key: _fetch(key, company, start, end, branch)["rows"]
    days = fetch("sales_by_day")
    earlier = _fetch("sales_by_day", company, start - back, end - back, branch)
    sales, before = {k: sum(float(d[k] or 0) for d in days) for k in ("sales", "revenue", "total")}, float(earlier["totals"].get("total") or 0)
    profit = _fetch("profit_by_branch", company, start, end, branch)["totals"]
    kpis = compute_sales_kpis([sales["total"]], [before], 0)
    kpis.update(
        invoice_count=int(sales["sales"]), average_basket=round(sales["total"] / sales["sales"], 2) if sales["sales"] else 0.0,
        gross_profit_today=round(float(profit.get("profit") or 0), 2),
        gross_margin_pct=round(100 * float(profit.get("profit") or 0) / float(profit["revenue"]), 2) if profit.get("revenue") else 0.0,
    )
    items = fetch("sales_by_item")
    top = lambda field: [{"item_code": r["item_code"], "item_name": r["item_name"], "qty_sold": r["qty"], "revenue": r["revenue"]} for r in sorted(items, key=lambda r: -float(r[field] or 0))[:10]]
    split: dict[str, float] = {}
    for r in fetch("sales_by_category"):
        split[r["segment"]] = round(split.get(r["segment"], 0) + float(r["revenue"] or 0), 2)
    low = fetch("low_stock")
    expiring = {"days_30": 0.0, "days_60": 0.0, "days_90": 0.0}
    for r in fetch("batch_expiry"):
        left = int(r["days_left"])
        if 0 <= left <= 90:
            expiring["days_30" if left <= 30 else "days_60" if left <= 60 else "days_90"] += float(r["value"] or 0)

    here = {"company": company, **({"branch_warehouse": branch} if branch else {})}
    count = lambda doctype, **filters: frappe.db.count(doctype, {**here, **filters})
    period = ["between", [str(start), f"{end} 23:59:59"]]
    failed = frappe.db.count("Compliance Message Queue", {"company": company, "status": ["in", ["Failed", "Rejected"]]})
    conflicts = frappe.db.count("POS Sync Exception", {"status": "Open"})
    claims = {s: frappe.db.count("Insurance Claim", {"company": company, "status": ["in", v]}) for s, v in {"pending": ["Draft", "Submitted", "Resubmitted"], "rejected": ["Rejected"]}.items()}
    dues = frappe.db.sql(
        """SELECT COALESCE(SUM(outstanding_amount), 0) FROM `tabPurchase Invoice` WHERE company = %(company)s AND docstatus = 1 AND outstanding_amount > 0
        AND COALESCE(due_date, posting_date) <= %(until)s""", {"company": company, "until": today + timedelta(days=7)},
    )[0][0]
    allowed = permitted_values(person, "Warehouse") if person != "Administrator" else []
    shops = frappe.get_all("Warehouse", filters={"company": company, "is_group": 0, "disabled": 0, "pharmacy_location_type": ["in", ["", "Shop", "Warehouse"]]}, pluck="name", order_by="name")
    return {
        "as_of_date": str(end), "from_date": str(start), "to_date": str(end), "branch_warehouse": branch or "All Branches", "currency": frappe.db.get_value("Company", company, "default_currency"),
        "branches": [b for b in shops if not allowed or b in allowed], "all_branches_allowed": not allowed,
        "sales": kpis, "daily": [{"day": str(d["day"]), "total": d["total"]} for d in days],
        "cash_position": [{"mode_of_payment": r["mode"], "total": r["total"]} for r in fetch("sales_by_payment")],
        "rx_otc_split": [{"segment": k, "revenue": v} for k, v in split.items()],
        "top_items": top("revenue"), "top_items_by_qty": top("qty"),
        "stock_alerts": {"out_of_stock": sum(float(r["qty"] or 0) <= 0 for r in low), "low_stock": sum(float(r["qty"] or 0) > 0 for r in low)},
        "expiry_risk_at_cost": {k: round(v, 2) for k, v in expiring.items()},
        "online_orders": {
            "new": count("Delivery Order", status=["in", ["New", "Rx Review"]]), "out_for_delivery": count("Delivery Order", status="Out for Delivery"),
            "delivered_today": count("Delivery Order", status="Delivered", delivered_at=period),
        },
        "insurance_summary": {
            "pending_claims": claims["pending"], "rejected_claims": claims["rejected"],
            "receivable_amount": _total(company, "insurance_ageing", "total", start, end, None),
        },
        "pending_approvals": {
            "quarantine_returns": count("POS Invoice", docstatus=1, is_return=1, quarantine_released_by=["is", "not set"]), "sync_conflicts": conflicts,
            "purchase_orders": frappe.db.count("Purchase Order", {"company": company, "docstatus": 0}),
        },
        "supplier_dues_this_week": round(float(dues or 0), 2),
        "compliance_health": {
            "eta_queued": frappe.db.count("Compliance Message Queue", {"company": company, "status": ["in", ["Pending", "Retry"]]}), "eta_failed": failed, "sync_conflicts": conflicts,
        },
    }


def retry_failed_compliance_messages(company: str) -> dict:
    """Reset failed ETA messages to Retry and immediately dispatch (SRS §4.13 Compliance Health)."""
    import frappe
    from nexus_pharmacy.api.pos import dispatch_pending_compliance_messages
    from nexus_pharmacy.api.security import ACCOUNTING_ROLES, assert_company_access, log_audit_event, require_role

    require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    failed_rows = frappe.get_all(
        "Compliance Message Queue",
        filters={"company": company, "status": "Failed"},
        pluck="name",
    )
    for name in failed_rows:
        frappe.db.set_value("Compliance Message Queue", name, {"status": "Retry", "attempts": 0})
    log_audit_event(action="compliance_messages_retried", reference_doctype="Company", reference_name=company, after_data={"count": len(failed_rows)})
    dispatch_pending_compliance_messages()
    return {"requeued": len(failed_rows)}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_home_dashboard = frappe.whitelist(methods=["POST"])(get_home_dashboard)
        retry_failed_compliance_messages = frappe.whitelist(methods=["POST"])(retry_failed_compliance_messages)
except ImportError:
    pass
