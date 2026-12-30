"""Shift & Cash Z-Report Summary (REP-04)."""

from __future__ import annotations

from typing import Any, cast


def execute(filters=None):
    import frappe
    from nexus_pharmacy.api.security import report_companies

    filters = filters or {}
    columns = [
        {"label": "Closing Entry", "fieldname": "name", "fieldtype": "Link", "options": "POS Closing Entry", "width": 150},
        {"label": "Posting Date", "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
        {"label": "POS Profile", "fieldname": "pos_profile", "fieldtype": "Link", "options": "POS Profile", "width": 150},
        {"label": "Cashier", "fieldname": "user", "fieldtype": "Data", "width": 180},
        {"label": "Opening Float", "fieldname": "opening_amount", "fieldtype": "Currency", "width": 120},
        {"label": "Expected", "fieldname": "expected_amount", "fieldtype": "Currency", "width": 120},
        {"label": "Counted", "fieldname": "closing_amount", "fieldtype": "Currency", "width": 120},
        {"label": "Over / Short", "fieldname": "difference", "fieldtype": "Currency", "width": 120},
    ]

    rows = cast(
        list[dict[str, Any]],
        frappe.db.sql(
            """
            SELECT
                pce.name,
                pce.posting_date,
                pce.pos_profile,
                COALESCE(NULLIF(pce.till_cashier, ''), pce.user) AS user,
                COALESCE(SUM(pcd.opening_amount), 0) AS opening_amount,
                COALESCE(SUM(pcd.expected_amount), 0) AS expected_amount,
                COALESCE(SUM(pcd.closing_amount), 0) AS closing_amount,
                COALESCE(SUM(pcd.difference), 0) AS difference
            FROM `tabPOS Closing Entry` pce
            LEFT JOIN `tabPOS Closing Entry Detail` pcd ON pcd.parent = pce.name
                AND pcd.mode_of_payment IN (SELECT name FROM `tabMode of Payment` WHERE type = 'Cash')
            WHERE pce.docstatus = 1 AND pce.company IN %(companies)s
              AND pce.posting_date BETWEEN %(from_date)s AND %(to_date)s
            GROUP BY pce.name, pce.posting_date, pce.pos_profile, pce.user, pce.till_cashier
            ORDER BY pce.posting_date DESC
            """,
            {
                "companies": report_companies(filters),
                "from_date": filters.get("from_date", "2026-01-01"),
                "to_date": filters.get("to_date", "2026-12-31"),
            },
            as_dict=True,
        ),
    )
    return columns, rows
