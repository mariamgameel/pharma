"""Batch-Cost Profit per Item & Category Report (REP-02)."""

from __future__ import annotations

from typing import Any, cast


def compute_item_profit_row(
    item_code: str,
    brand_name: str,
    category: str,
    qty_sold: float,
    net_revenue: float,
    batch_cost_total: float,
) -> dict[str, Any]:
    profit = round(net_revenue - batch_cost_total, 2)
    margin_pct = round((profit / net_revenue) * 100, 2) if net_revenue > 0 else 0.0
    return {
        "item_code": item_code,
        "brand_name": brand_name,
        "category": category,
        "qty_sold": round(qty_sold, 2),
        "net_revenue": round(net_revenue, 2),
        "batch_cost": round(batch_cost_total, 2),
        "gross_profit": profit,
        "margin_pct": margin_pct,
    }


def execute(filters=None):
    import frappe
    from nexus_pharmacy.api.security import report_companies

    filters = filters or {}
    columns = [
        {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 140},
        {"label": "Brand", "fieldname": "brand_name", "fieldtype": "Data", "width": 170},
        {"label": "Category", "fieldname": "category", "fieldtype": "Data", "width": 130},
        {"label": "Qty Sold", "fieldname": "qty_sold", "fieldtype": "Float", "width": 90},
        {"label": "Net Revenue", "fieldname": "net_revenue", "fieldtype": "Currency", "width": 130},
        {"label": "Batch Cost", "fieldname": "batch_cost", "fieldtype": "Currency", "width": 130},
        {"label": "Gross Profit", "fieldname": "gross_profit", "fieldtype": "Currency", "width": 130},
        {"label": "Margin %", "fieldname": "margin_pct", "fieldtype": "Percent", "width": 100},
    ]

    rows = cast(
        list[dict[str, Any]],
        frappe.db.sql(
            """
            SELECT
                pii.item_code,
                COALESCE(i.brand_name_en, i.item_name) AS brand_name,
                i.item_group AS category,
                SUM(pii.stock_qty) AS qty_sold,
                SUM(pii.net_amount) AS net_revenue,
                SUM(pii.stock_qty * COALESCE(bc.unit_cost, NULLIF(i.valuation_rate, 0), 0)) AS batch_cost
            FROM `tabPOS Invoice Item` pii
            JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
            JOIN `tabItem` i ON i.name = pii.item_code
            LEFT JOIN (
                -- What each batch was received at; ERPNext v15 records batch movements in bundles.
                SELECT sbe.batch_no, SUM(sbe.qty * sbe.incoming_rate) / SUM(sbe.qty) AS unit_cost
                FROM `tabSerial and Batch Entry` sbe
                JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent
                WHERE sbb.docstatus = 1 AND sbb.is_cancelled = 0
                  AND sbb.type_of_transaction = 'Inward' AND sbe.qty > 0 AND sbb.voucher_type != 'POS Invoice'
                GROUP BY sbe.batch_no
            ) bc ON bc.batch_no = pii.batch_no
            WHERE pi.docstatus = 1 AND pi.company IN %(companies)s
              AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
            GROUP BY pii.item_code, brand_name, i.item_group
            ORDER BY net_revenue DESC
            """,
            {
                "companies": report_companies(filters),
                "from_date": filters.get("from_date", "2026-01-01"),
                "to_date": filters.get("to_date", "2026-12-31"),
            },
            as_dict=True,
        ),
    )

    data = [
        compute_item_profit_row(
            item_code=str(r["item_code"]),
            brand_name=str(r["brand_name"]),
            category=str(r["category"] or "General"),
            qty_sold=float(r["qty_sold"] or 0),
            net_revenue=float(r["net_revenue"] or 0),
            batch_cost_total=float(r["batch_cost"] or 0),
        )
        for r in rows
    ]
    return columns, data
