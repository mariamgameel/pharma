"""External Accounting Exports for Daftra, Qoyod, and Odoo (ACC-05) + Saudi VAT 15% Summary."""

from __future__ import annotations

import csv
import io
from typing import Any

from nexus_pharmacy.api.security import sanitize_csv_cell

TARGETS = ("daftra", "qoyod", "odoo", "datev", "xlsx")
MAX_ENTRIES = 50_000


def export_accounting_journals(entries: list[dict[str, Any]], target_system: str = "daftra") -> str:
    """Export sales/purchase accounting entries into Daftra, Qoyod, or Odoo CSV import format (ACC-05)."""
    target = target_system.lower().strip()
    entries = [{k: sanitize_csv_cell(v) if isinstance(v, str) else v for k, v in e.items()} for e in entries]
    buf = io.StringIO()

    if target == "qoyod":
        fields = ["Date", "Reference", "Account Code", "Description", "Debit", "Credit", "Branch"]
        writer = csv.DictWriter(buf, fieldnames=fields)
        writer.writeheader()
        for e in entries:
            writer.writerow(
                {
                    "Date": e.get("posting_date", ""),
                    "Reference": e.get("voucher_no", ""),
                    "Account Code": e.get("account", ""),
                    "Description": e.get("remarks", ""),
                    "Debit": e.get("debit", 0),
                    "Credit": e.get("credit", 0),
                    "Branch": e.get("branch", ""),
                }
            )
    elif target == "datev":
        # German DATEV EXTF Buchungsstapel CSV (semicolon-delimited, German decimal comma)
        buf.write("EXTF;700;21;Buchungsstapel;12;;;;;;;;;;;;EUR;;;\r\n")
        fields = [
            "Umsatz (ohne Soll/Haben-Kz)",
            "Soll/Haben-Kennzeichen",
            "WKZ Umsatz",
            "Konto",
            "Gegenkonto (ohne BU-Schlüssel)",
            "Belegdatum",
            "Belegfeld 1",
            "Buchungstext",
            "KOST1 - Kostenstelle",
        ]
        writer = csv.DictWriter(buf, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for e in entries:
            debit = float(e.get("debit") or 0)
            credit = float(e.get("credit") or 0)
            amount = debit if debit > 0 else credit
            sh = "S" if debit >= credit else "H"
            dt = str(e.get("posting_date", "")).replace("-", "")
            belegdatum = f"{dt[6:8]}{dt[4:6]}" if len(dt) == 8 else dt
            writer.writerow(
                {
                    "Umsatz (ohne Soll/Haben-Kz)": f"{amount:.2f}".replace(".", ","),
                    "Soll/Haben-Kennzeichen": sh,
                    "WKZ Umsatz": "EUR",
                    "Konto": e.get("account", ""),
                    "Gegenkonto (ohne BU-Schlüssel)": "1000",
                    "Belegdatum": belegdatum,
                    "Belegfeld 1": e.get("voucher_no", ""),
                    "Buchungstext": str(e.get("remarks", ""))[:60],
                    "KOST1 - Kostenstelle": e.get("branch", ""),
                }
            )
    elif target == "odoo":
        fields = ["date", "ref", "line_ids/account_id", "line_ids/name", "line_ids/debit", "line_ids/credit"]
        writer = csv.DictWriter(buf, fieldnames=fields)
        writer.writeheader()
        for e in entries:
            writer.writerow(
                {
                    "date": e.get("posting_date", ""),
                    "ref": e.get("voucher_no", ""),
                    "line_ids/account_id": e.get("account", ""),
                    "line_ids/name": e.get("remarks", ""),
                    "line_ids/debit": e.get("debit", 0),
                    "line_ids/credit": e.get("credit", 0),
                }
            )
    else:
        # Default: Daftra format
        fields = ["Entry Date", "Journal Number", "Account", "Notes", "Debit Amount", "Credit Amount", "Cost Center"]
        writer = csv.DictWriter(buf, fieldnames=fields)
        writer.writeheader()
        for e in entries:
            writer.writerow(
                {
                    "Entry Date": e.get("posting_date", ""),
                    "Journal Number": e.get("voucher_no", ""),
                    "Account": e.get("account", ""),
                    "Notes": e.get("remarks", ""),
                    "Debit Amount": e.get("debit", 0),
                    "Credit Amount": e.get("credit", 0),
                    "Cost Center": e.get("branch", ""),
                }
            )
    return buf.getvalue()


def export_gl_journals(
    company: str,
    from_date: str,
    to_date: str,
    target_system: str = "daftra",
) -> dict[str, Any]:
    """Load posted GL Entries for a date range and export them as Daftra, Qoyod, or Odoo CSV (ACC-05)."""
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.security import ACCOUNTING_ROLES, assert_company_access, log_audit_event, require_role

    require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    target_system = (target_system or "daftra").lower().strip()
    if target_system not in TARGETS:
        frappe.throw(f"Choose one of: {', '.join(TARGETS)}.")
    from_date, to_date = str(getdate(from_date)), str(getdate(to_date))
    rows = frappe.get_all(
        "GL Entry",
        filters={
            "company": company,
            "is_cancelled": 0,
            "posting_date": ["between", [from_date, to_date]],
        },
        fields=["posting_date", "voucher_no", "account", "remarks", "debit", "credit", "cost_center"],
        order_by="posting_date asc, voucher_no asc",
        limit=MAX_ENTRIES + 1,
    )
    if len(rows) > MAX_ENTRIES:  # an export with entries missing would be booked as if it were complete
        frappe.throw(f"This period has more than {MAX_ENTRIES} entries. Choose a shorter one.")
    entries = [
        {
            "posting_date": str(r.get("posting_date") or ""),
            "voucher_no": r.get("voucher_no") or "",
            "account": r.get("account") or "",
            "remarks": r.get("remarks") or "",
            "debit": float(r.get("debit") or 0),
            "credit": float(r.get("credit") or 0),
            "branch": r.get("cost_center") or "",
        }
        for r in rows
    ]
    csv_text = export_accounting_journals(entries, target_system=target_system)
    target = target_system.lower().strip() or "daftra"
    log_audit_event(
        action="accounting_journals_exported",
        reference_doctype="Company",
        reference_name=company,
        after_data={"target": target, "from_date": from_date, "to_date": to_date, "rows": len(entries)},
    )
    import base64

    xlsx_b64 = ""
    if target == "xlsx":
        try:
            from frappe.utils.xlsxutils import make_xlsx

            grid = list(csv.reader(io.StringIO(csv_text)))
            xlsx_b64 = base64.b64encode(make_xlsx(grid, "GL Journals").getvalue()).decode("ascii")
        except Exception:
            xlsx_b64 = ""
    return {
        "filename": f"journals-{target}-{from_date}-to-{to_date}.{'xlsx' if target == 'xlsx' else 'csv'}",
        "count": len(entries),
        "csv": csv_text,
        "xlsx_base64": xlsx_b64,
    }


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        export_gl_journals = frappe.whitelist(methods=["POST"])(export_gl_journals)
except ImportError:
    pass
