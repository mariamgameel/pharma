"""Germany VAT Summary Report (ACC-04): UStVA 19% Standard vs 7% Reduced Output VAT + Vorsteuer Input VAT."""

from __future__ import annotations

from datetime import date


def classify_germany_vat_line(item_tax_template: str | None, net_amount: float, item_vat_rate: float = 0.0) -> tuple[str, float]:
    """Classify a German invoice line into 19% Standard (Kz 81) vs 7% Reduced (Kz 86)."""
    tpl = (item_tax_template or "").lower()
    if item_vat_rate == 0.07 or "7%" in tpl or "reduced" in tpl or "ermäßigt" in tpl:
        return "Kz 86 — Ermäßigter Steuersatz (7% EUR)", round(net_amount * 0.07, 2)
    rate = item_vat_rate if item_vat_rate > 0 else 0.19
    return "Kz 81 — Regelsteuersatz (19% EUR)", round(net_amount * rate, 2)


def execute(filters=None):
    import frappe
    from nexus_pharmacy.api.security import report_companies

    filters = filters or {}
    today = date.today()
    from_date = filters.get("from_date", f"{today.year}-01-01")
    to_date = filters.get("to_date", f"{today.year}-12-31")
    companies = report_companies(filters)

    columns = [
        {"label": "UStVA Tax Category", "fieldname": "tax_category", "fieldtype": "Data", "width": 320},
        {"label": "Document Count", "fieldname": "invoice_count", "fieldtype": "Int", "width": 130},
        {"label": "Net Amount (EUR)", "fieldname": "net_amount", "fieldtype": "Currency", "width": 160},
        {"label": "VAT Amount (EUR)", "fieldname": "vat_amount", "fieldtype": "Currency", "width": 160},
        {"label": "Gross Total (EUR)", "fieldname": "gross_total", "fieldtype": "Currency", "width": 160},
    ]

    company_clause = " AND p.company IN %(companies)s"
    params = {"from_date": from_date, "to_date": to_date, "companies": companies}

    output_lines = frappe.db.sql(
        f"""
        SELECT p.name AS doc_name, i.item_tax_template, i.net_amount
        FROM `tabPOS Invoice Item` i
        JOIN `tabPOS Invoice` p ON p.name = i.parent
        WHERE p.docstatus = 1 AND p.posting_date BETWEEN %(from_date)s AND %(to_date)s {company_clause}
        UNION ALL
        SELECT p.name AS doc_name, i.item_tax_template, i.net_amount
        FROM `tabSales Invoice Item` i
        JOIN `tabSales Invoice` p ON p.name = i.parent
        WHERE p.docstatus = 1 AND COALESCE(p.is_pos, 0) = 0 AND p.posting_date BETWEEN %(from_date)s AND %(to_date)s {company_clause}
        """,
        params,
        as_dict=True,
    )

    buckets: dict[str, dict] = {}
    for row in output_lines:
        net = float(row.get("net_amount") or 0.0)
        cat, vat = classify_germany_vat_line(row.get("item_tax_template"), net)
        b = buckets.setdefault(cat, {"docs": set(), "net": 0.0, "vat": 0.0})
        b["docs"].add(row["doc_name"])
        b["net"] += net
        b["vat"] += vat

    pi_rows = frappe.db.sql(
        f"""
        SELECT COUNT(p.name) AS cnt, SUM(p.net_total) AS net_amount, SUM(COALESCE(p.total_taxes_and_charges, 0)) AS vat_amount
        FROM `tabPurchase Invoice` p
        WHERE p.docstatus = 1 AND p.posting_date BETWEEN %(from_date)s AND %(to_date)s {company_clause}
        """,
        params,
        as_dict=True,
    )

    data = []
    for cat, vals in buckets.items():
        net_val = round(vals["net"], 2)
        vat_val = round(vals["vat"], 2)
        data.append(
            {
                "tax_category": cat,
                "invoice_count": len(vals["docs"]),
                "net_amount": net_val,
                "vat_amount": vat_val,
                "gross_total": round(net_val + vat_val, 2),
            }
        )

    if pi_rows and (pi_rows[0].get("cnt") or 0) > 0:
        pi_net = round(float(pi_rows[0].get("net_amount") or 0), 2)
        pi_vat = round(float(pi_rows[0].get("vat_amount") or 0), 2)
        data.append(
            {
                "tax_category": "Kz 66 — Abziehbare Vorsteuer (Input VAT)",
                "invoice_count": int(pi_rows[0]["cnt"]),
                "net_amount": pi_net,
                "vat_amount": pi_vat,
                "gross_total": round(pi_net + pi_vat, 2),
            }
        )

    return columns, data
