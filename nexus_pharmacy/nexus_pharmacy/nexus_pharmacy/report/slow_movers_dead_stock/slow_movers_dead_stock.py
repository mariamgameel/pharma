"""Slow Movers & Dead Stock Report (REP-03)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, cast


def classify_movement_speed(stock_qty: float, qty_sold_90d: float) -> str:
    if stock_qty <= 0:
        return "Out of Stock"
    if qty_sold_90d <= 0:
        return "Dead Stock (0 sales / 90d)"
    if qty_sold_90d < stock_qty * 0.25:
        return "Slow Mover"
    return "Healthy"


def execute(filters=None):
    import frappe
    from nexus_pharmacy.api.security import report_companies

    filters = filters or {}
    cutoff = date.today() - timedelta(days=int(filters.get("days", 90)))
    columns = [
        {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 140},
        {"label": "Brand", "fieldname": "brand_name", "fieldtype": "Data", "width": 170},
        {"label": "Stock Qty", "fieldname": "stock_qty", "fieldtype": "Float", "width": 100},
        {"label": "Sold (Period)", "fieldname": "qty_sold", "fieldtype": "Float", "width": 110},
        {"label": "Stock Value at Cost", "fieldname": "stock_value", "fieldtype": "Currency", "width": 150},
        {"label": "Status", "fieldname": "status", "fieldtype": "Data", "width": 180},
    ]

    rows = cast(
        list[dict[str, Any]],
        frappe.db.sql(
            """
            SELECT
                b.item_code,
                COALESCE(i.brand_name_en, i.item_name) AS brand_name,
                SUM(b.actual_qty) AS stock_qty,
                SUM(b.stock_value) AS stock_value,
                COALESCE((
                    SELECT SUM(pii.stock_qty)
                    FROM `tabPOS Invoice Item` pii
                    JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
                    WHERE pi.docstatus = 1 AND pi.is_return = 0 AND pi.company IN %(companies)s
                      AND pi.posting_date >= %(cutoff)s
                      AND pii.item_code = b.item_code
                ), 0) AS qty_sold
            FROM `tabBin` b
            JOIN `tabItem` i ON i.name = b.item_code
            JOIN `tabWarehouse` w ON w.name = b.warehouse
            WHERE b.actual_qty > 0 AND w.company IN %(companies)s
            GROUP BY b.item_code, brand_name
            ORDER BY qty_sold ASC, stock_value DESC
            """,
            {"cutoff": cutoff, "companies": report_companies(filters)},
            as_dict=True,
        ),
    )

    data = []
    for r in rows:
        stock_qty = float(r["stock_qty"] or 0)
        sold = float(r["qty_sold"] or 0)
        status = classify_movement_speed(stock_qty, sold)
        if status in ("Dead Stock (0 sales / 90d)", "Slow Mover"):
            data.append(
                {
                    "item_code": r["item_code"],
                    "brand_name": r["brand_name"],
                    "stock_qty": stock_qty,
                    "qty_sold": sold,
                    "stock_value": round(float(r["stock_value"] or 0), 2),
                    "status": status,
                }
            )
    return columns, data
