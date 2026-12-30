"""Insurance Receivables Ageing & Rejection Rates Report (INS-05, REP-05)."""

from __future__ import annotations

from datetime import date
from typing import Any


def compute_insurer_ageing_and_rejections(
    claims: list[dict[str, Any]],
    as_of: date | None = None,
) -> list[dict[str, Any]]:
    """Aggregate open receivables into 0-30 / 31-60 / 61-90 / 90+ day buckets and rejection rates per insurer."""
    ref = as_of or date.today()
    by_insurer: dict[str, dict[str, Any]] = {}
    for c in claims:
        insurer = str(c.get("insurer_name") or c.get("contract") or "Unknown")
        rec = by_insurer.setdefault(
            insurer,
            {
                "insurer": insurer,
                "total_claims": 0,
                "rejected_claims": 0,
                "bucket_0_30": 0.0,
                "bucket_31_60": 0.0,
                "bucket_61_90": 0.0,
                "bucket_90_plus": 0.0,
                "total_receivable": 0.0,
            },
        )
        rec["total_claims"] += 1
        status = str(c.get("status") or "")
        if status == "Rejected":
            rec["rejected_claims"] += 1
        if status == "Paid":
            continue
        amt = float(c.get("insurer_share") or 0.0)
        raw_dt = str(c.get("claim_date") or c.get("creation") or ref.isoformat())[:10]
        try:
            dt = date.fromisoformat(raw_dt)
        except ValueError:
            dt = ref
        age = max(0, (ref - dt).days)
        if age <= 30:
            rec["bucket_0_30"] += amt
        elif age <= 60:
            rec["bucket_31_60"] += amt
        elif age <= 90:
            rec["bucket_61_90"] += amt
        else:
            rec["bucket_90_plus"] += amt
        rec["total_receivable"] += amt

    out = []
    for rec in by_insurer.values():
        total = rec["total_claims"]
        rec["rejection_rate_pct"] = round((rec["rejected_claims"] / total) * 100.0, 2) if total else 0.0
        for k in ("bucket_0_30", "bucket_31_60", "bucket_61_90", "bucket_90_plus", "total_receivable"):
            rec[k] = round(rec[k], 2)
        out.append(rec)
    return sorted(out, key=lambda r: -r["total_receivable"])


def execute(filters=None):
    import frappe
    from nexus_pharmacy.api.security import report_companies

    filters = filters or {}
    columns = [
        {"label": "Insurer / TPA", "fieldname": "insurer", "fieldtype": "Data", "width": 200},
        {"label": "Claims", "fieldname": "total_claims", "fieldtype": "Int", "width": 80},
        {"label": "Rejected", "fieldname": "rejected_claims", "fieldtype": "Int", "width": 90},
        {"label": "Rejection %", "fieldname": "rejection_rate_pct", "fieldtype": "Percent", "width": 100},
        {"label": "0-30 Days", "fieldname": "bucket_0_30", "fieldtype": "Currency", "width": 115},
        {"label": "31-60 Days", "fieldname": "bucket_31_60", "fieldtype": "Currency", "width": 115},
        {"label": "61-90 Days", "fieldname": "bucket_61_90", "fieldtype": "Currency", "width": 115},
        {"label": "90+ Days", "fieldname": "bucket_90_plus", "fieldtype": "Currency", "width": 115},
        {"label": "Total Receivable", "fieldname": "total_receivable", "fieldtype": "Currency", "width": 135},
    ]
    contracts = {
        c["name"]: c.get("insurer_name") or c["name"]
        for c in frappe.get_all("Insurance Contract", fields=["name", "insurer_name"])
    }
    rows = frappe.get_all(
        "Insurance Claim",
        filters={"company": ["in", report_companies(filters)], "status": ["!=", "Cancelled"]},
        fields=["name", "contract", "status", "insurer_share", "creation"],
    )
    enriched = [{**r, "insurer_name": contracts.get(r.get("contract") or "", r.get("contract") or "")} for r in rows]
    return columns, compute_insurer_ageing_and_rejections(enriched)
