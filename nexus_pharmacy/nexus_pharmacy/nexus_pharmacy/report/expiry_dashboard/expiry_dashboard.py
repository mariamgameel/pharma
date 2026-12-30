"""Expiry Dashboard Script Report (STK-03): Expired, <30, <60, <90, <180 days with value at cost."""

from __future__ import annotations

from datetime import date


def classify_expiry_bucket(expiry_date: date | None, reference_date: date) -> tuple[int | None, str]:
    if not expiry_date:
        return None, "No Expiry"
    days_left = (expiry_date - reference_date).days
    if days_left <= 0:
        return days_left, "Expired"
    if days_left <= 30:
        return days_left, "0-30 Days"
    if days_left <= 60:
        return days_left, "31-60 Days"
    if days_left <= 90:
        return days_left, "61-90 Days"
    if days_left <= 180:
        return days_left, "91-180 Days"
    return days_left, "> 180 Days"


def execute(filters=None):
    import frappe
    from nexus_pharmacy.api.security import report_companies

    filters = filters or {}
    ref_date = date.today()
    columns = [
        {"label": "Item Code", "fieldname": "item_code", "fieldtype": "Link", "options": "Item", "width": 140},
        {"label": "Brand (EN)", "fieldname": "brand_name_en", "fieldtype": "Data", "width": 160},
        {"label": "Batch", "fieldname": "batch_no", "fieldtype": "Link", "options": "Batch", "width": 130},
        {"label": "Warehouse", "fieldname": "warehouse", "fieldtype": "Link", "options": "Warehouse", "width": 150},
        {"label": "Expiry Date", "fieldname": "expiry_date", "fieldtype": "Date", "width": 100},
        {"label": "Days Left", "fieldname": "days_left", "fieldtype": "Int", "width": 85},
        {"label": "Risk Bucket", "fieldname": "bucket", "fieldtype": "Data", "width": 110},
        {"label": "Qty", "fieldname": "qty", "fieldtype": "Float", "width": 80},
        {"label": "Value at Cost", "fieldname": "value_at_cost", "fieldtype": "Currency", "width": 120},
    ]

    # ERPNext v15 records batch movements in bundles, not on the stock ledger row.
    conditions = ["b.disabled = 0", "sbb.docstatus = 1", "sbb.is_cancelled = 0"]
    params = []
    if filters.get("warehouse"):
        conditions.append("sbe.warehouse = %s")
        params.append(filters["warehouse"])
    conditions.append("sbb.company IN %s")
    params.append(report_companies(filters))

    rows = frappe.db.sql(
        f"""
        SELECT
            b.item AS item_code,
            COALESCE(i.brand_name_en, i.item_name) AS brand_name_en,
            b.name AS batch_no,
            sbe.warehouse,
            b.expiry_date,
            SUM(sbe.qty) AS qty,
            SUM(sbe.stock_value_difference) AS stock_value
        FROM `tabSerial and Batch Entry` sbe
        JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent
        JOIN `tabBatch` b ON b.name = sbe.batch_no
        JOIN `tabItem` i ON i.name = b.item
        WHERE {' AND '.join(conditions)}
          AND sbb.voucher_type != 'POS Invoice'
        GROUP BY b.item, brand_name_en, b.name, sbe.warehouse, b.expiry_date
        HAVING SUM(sbe.qty) > 0
        ORDER BY b.expiry_date ASC
        """,
        tuple(params),
        as_dict=True,
    )

    data = []
    for row in rows:
        days_left, bucket = classify_expiry_bucket(row.get("expiry_date"), ref_date)
        data.append(
            {
                "item_code": row["item_code"],
                "brand_name_en": row["brand_name_en"],
                "batch_no": row["batch_no"],
                "warehouse": row["warehouse"],
                "expiry_date": row["expiry_date"],
                "days_left": days_left,
                "bucket": bucket,
                "qty": float(row["qty"]),
                "value_at_cost": round(float(row["stock_value"] or 0), 2),
            }
        )
    return columns, data
