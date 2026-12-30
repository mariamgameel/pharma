"""The till's management screens: expenses, accounts, suppliers, orders, claims, items, customers, privacy records and settings."""

from __future__ import annotations

import json
import math
import os
from datetime import date, timedelta
from typing import Any

import requests

from nexus_pharmacy.api.security import (
    ACCOUNTING_ROLES,
    CLAIM_ROLES,
    MANAGEMENT_ROLES,
    PHI_ALLOWED_ROLES,
    PHARMACIST_ROLES,
    STAFF_ROLES,
    STOCK_ROLES,
    as_bool,
    assert_branch,
    assert_company_access,
    assert_warehouse_access,
    log_audit_event,
    mask_sensitive_value,
    permitted_companies,
    require_role,
    service_headers,
    verify_second_user_pin,
)

STOCK_READERS = tuple(dict.fromkeys(STOCK_ROLES + ACCOUNTING_ROLES))
CLAIM_READERS = tuple(dict.fromkeys(CLAIM_ROLES + ACCOUNTING_ROLES))


def _load(raw: Any) -> Any:
    return json.loads(raw) if isinstance(raw, str) else raw


def _amount(value: Any, what: str = "amount", zero_ok: bool = False) -> float:
    import frappe

    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        number = math.nan
    if not math.isfinite(number) or number < 0 or (number == 0 and not zero_ok) or number > 1e9:
        frappe.throw(f"Enter a valid {what}.")
    return number


def _has_role(person: str, roles) -> bool:
    import frappe

    return person == "Administrator" or bool(set(frappe.get_roles(person)) & (set(roles) | {"System Manager"}))


def _belongs(doctype: str, name: str, company: str) -> str:
    """The record must be one of this company's."""
    import frappe

    if not name or frappe.db.get_value(doctype, name, "company") != company:
        frappe.throw(f"{doctype} {name} was not found in {company}.")
    return name


def _mode_account(mode: str, company: str) -> str:
    import frappe

    account = frappe.db.get_value("Mode of Payment Account", {"parent": mode, "company": company}, "default_account")
    if not account:
        frappe.throw(f"Set the account of payment method {mode} for {company} in the back office first.")
    return str(account)


def _journal(company: str, day: str | None, debit: str, credit: str, amount: float, remark: str, kind: str, cost_center: str | None = None, **more) -> str:
    import frappe
    from frappe.utils import getdate, nowdate

    posting = str(getdate(day)) if day else nowdate()
    if posting > nowdate():
        frappe.throw("The date is in the future.")
    center = cost_center or frappe.db.get_value("Company", company, "cost_center")
    doc = frappe.get_doc(
        {
            "doctype": "Journal Entry", "voucher_type": "Journal Entry", "company": company, "posting_date": posting, "user_remark": remark[:500],
            "pharmacy_entry_kind": kind, **more,
            "accounts": [
                {"account": debit, "debit_in_account_currency": amount, "cost_center": center},
                {"account": credit, "credit_in_account_currency": amount, "cost_center": center},
            ],
        }
    )
    doc.insert(ignore_permissions=True)
    doc.submit()
    return str(doc.name)


# Expenses and accounts (ACC-02..05)
def get_expense_options(company: str) -> dict[str, Any]:
    import frappe

    require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    leaf = {"company": company, "is_group": 0, "disabled": 0}
    return {
        "accounts": frappe.get_all("Account", filters={**leaf, "root_type": "Expense"}, fields=["name", "account_name"], order_by="account_name", limit=300),
        "cost_centers": frappe.get_all("Cost Center", filters=leaf, pluck="name", order_by="name"),
        "paid_from": frappe.get_all("Mode of Payment Account", filters={"company": company}, pluck="parent", order_by="parent"),
    }


def record_expense(company: str, account: str, amount: float, paid_from: str, note: str, cost_center: str | None = None, posting_date: str | None = None) -> dict[str, str]:
    """Rent, salaries, electricity... booked as a journal entry (ACC-03)."""
    import frappe

    person = require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    kind = frappe.db.get_value("Account", account, ["company", "root_type", "is_group"], as_dict=True)
    if not kind or kind["company"] != company or kind["root_type"] != "Expense" or kind["is_group"]:
        frappe.throw("Choose one of the company's expense accounts.")
    if cost_center:
        _belongs("Cost Center", cost_center, company)
    if not (note or "").strip():
        frappe.throw("Say what the expense was for.")
    value = _amount(amount)
    name = _journal(company, posting_date, account, _mode_account(paid_from, company), value, note.strip(), "Expense", cost_center)
    log_audit_event(action="expense_recorded", reference_doctype="Journal Entry", reference_name=name, after_data={"account": account, "amount": value, "by": person})
    return {"name": name}


def receive_customer_payment(company: str, customer: str, amount: float, mode: str) -> dict[str, Any]:
    """A customer pays back what they bought on credit (ACC-02)."""
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.reports import _fetch

    require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    value, today = _amount(amount), getdate() or date.today()
    frappe.db.get_value("Customer", customer, "name", for_update=True)  # two payments at once can't both pass the check below
    owed = next((r["total"] for r in _fetch("customer_credit", company, today, today, None)["rows"] if r["customer"] == customer), 0)
    if value > float(owed or 0) + 0.01:
        frappe.throw(f"{customer} owes {float(owed or 0):.2f}.")
    if mode in ("Customer Credit", "Insurance Share"):
        frappe.throw("Choose how the customer paid.")
    name = _journal(
        company, None, _mode_account(mode, company), _mode_account("Customer Credit", company), value, f"Credit paid back by {customer}", "Customer Payment", credit_customer=customer
    )
    log_audit_event(action="customer_credit_paid", reference_doctype="Journal Entry", reference_name=name, after_data={"customer": customer, "amount": value})
    return {"name": name, "still_owed": round(float(owed) - value, 2)}


def financial_statements(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Profit and loss for the period and balances at its end, from one row per account."""
    out: dict[str, Any] = {k: [] for k in ("income", "expense", "asset", "liability", "equity")}
    for r in rows:
        side = str(r["root_type"]).lower()
        profit_side = side in ("income", "expense")
        value = float((r["period"] if profit_side else r["closing"]) or 0)
        value = round(value if side in ("expense", "asset") else -value, 2)
        if value:
            out[side].append({"account": r["account"], "amount": value})
    totals = {side: round(sum(x["amount"] for x in lines), 2) for side, lines in out.items()}
    earned = round(-sum(float(r["closing"] or 0) for r in rows if r["root_type"] in ("Income", "Expense")), 2)
    return {
        **out, "totals": totals, "net_profit": round(totals["income"] - totals["expense"], 2),
        "profit_not_yet_closed": earned, "difference": round(totals["asset"] - totals["liability"] - totals["equity"] - earned, 2),
    }


ACCOUNT_TOTALS = """SELECT a.name AS account, a.root_type, SUM(CASE WHEN g.posting_date >= %(from_date)s AND COALESCE(g.voucher_type, '') != 'Period Closing Voucher'
        THEN g.debit - g.credit ELSE 0 END) AS period, SUM(g.debit - g.credit) AS closing
    FROM `tabGL Entry` g JOIN `tabAccount` a ON a.name = g.account
    WHERE g.company = %(company)s AND g.is_cancelled = 0 AND g.posting_date <= %(to_date)s
      AND (%(cost_center)s IS NULL OR g.cost_center = %(cost_center)s)
    GROUP BY a.name, a.root_type ORDER BY a.name"""
VAT_TOTALS = """SELECT g.account, ROUND(SUM(g.credit), 2) AS charged, ROUND(SUM(g.debit), 2) AS paid
    FROM `tabGL Entry` g JOIN `tabAccount` a ON a.name = g.account
    WHERE g.company = %(company)s AND g.is_cancelled = 0 AND a.account_type = 'Tax' AND g.posting_date BETWEEN %(from_date)s AND %(to_date)s
    GROUP BY g.account"""


def get_financials(company: str, from_date: str | None = None, to_date: str | None = None, cost_center: str | None = None) -> dict[str, Any]:
    """Profit and loss, balance sheet and VAT from the company's ledger (ACC-04, ACC-05)."""
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.reports import report_period

    person = require_role(ACCOUNTING_ROLES)
    assert_branch(person, company, None)
    if cost_center:
        _belongs("Cost Center", cost_center, company)
    try:
        start, end = report_period(from_date, to_date, getdate() or date.today())
    except ValueError as exc:
        frappe.throw(str(exc))
        return {}
    params = {"company": company, "from_date": start, "to_date": end, "cost_center": cost_center or None}
    vat = [dict(r) for r in frappe.db.sql(VAT_TOTALS, params, as_dict=True)]
    return {
        "from_date": str(start), "to_date": str(end), "currency": frappe.db.get_value("Company", company, "default_currency"),
        **financial_statements([dict(r) for r in frappe.db.sql(ACCOUNT_TOTALS, params, as_dict=True)]),
        "vat": {"accounts": vat, "due": round(sum(float(r["charged"] or 0) - float(r["paid"] or 0) for r in vat), 2)},
    }


# Suppliers and purchase orders (PUR-01..06)
SUPPLIERS = """SELECT s.name, s.supplier_name, s.mobile_no, s.email_id, s.payment_terms, s.pharmacy_discount_pct, s.bonus_buy_qty, s.bonus_free_qty,
        s.distributor_code, s.distributor_account_no, COALESCE(b.balance, 0) AS balance, COALESCE(b.overdue, 0) AS overdue
    FROM `tabSupplier` s LEFT JOIN (
        SELECT p.supplier, ROUND(SUM(p.outstanding_amount), 2) AS balance,
            ROUND(SUM(CASE WHEN COALESCE(p.due_date, p.posting_date) < %(today)s THEN p.outstanding_amount ELSE 0 END), 2) AS overdue
        FROM `tabPurchase Invoice` p WHERE p.company = %(company)s AND p.docstatus = 1 GROUP BY p.supplier
    ) b ON b.supplier = s.name WHERE s.disabled = 0 ORDER BY s.supplier_name LIMIT 1000"""
SUPPLIER_LEDGER = """SELECT g.posting_date AS day, g.voucher_type AS kind, g.voucher_no AS document, ROUND(g.credit, 2) AS bought, ROUND(g.debit, 2) AS paid
    FROM `tabGL Entry` g WHERE g.company = %(company)s AND g.party_type = 'Supplier' AND g.party = %(supplier)s AND g.is_cancelled = 0
    ORDER BY g.posting_date, g.creation LIMIT 2000"""


def list_suppliers(company: str) -> list[dict[str, Any]]:
    import frappe
    from frappe.utils import getdate

    require_role(STOCK_READERS)
    assert_company_access(company)
    return [dict(r) for r in frappe.db.sql(SUPPLIERS, {"company": company, "today": getdate()}, as_dict=True)]


def get_supplier_ledger(company: str, supplier: str) -> list[dict[str, Any]]:
    """What was bought from and paid to a supplier, with the running balance."""
    import frappe

    require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    balance, out = 0.0, []
    for r in frappe.db.sql(SUPPLIER_LEDGER, {"company": company, "supplier": supplier}, as_dict=True):
        balance = round(balance + float(r["bought"] or 0) - float(r["paid"] or 0), 2)
        out.append({**r, "balance": balance})
    return out


def save_supplier(company: str, supplier_name: str, values_json: str | dict, supplier: str | None = None) -> dict[str, str]:
    """Add a supplier or change its contact details, usual discount and bonus (PUR-01)."""
    import frappe
    from frappe.utils import validate_email_address

    require_role(MANAGEMENT_ROLES + ("Pharmacy Inventory Manager",))
    assert_company_access(company)
    given = _load(values_json) or {}
    if not (supplier_name or "").strip():
        frappe.throw("Enter the supplier's name.")
    email = str(given.get("email_id") or "").strip()
    if email and not validate_email_address(email):
        frappe.throw("Enter a valid email address.")
    discount, buy, free = (float(given.get(k) or 0) for k in ("pharmacy_discount_pct", "bonus_buy_qty", "bonus_free_qty"))
    if not 0 <= discount < 100 or not 0 <= buy <= 10_000 or not 0 <= free <= 10_000:
        frappe.throw("Check the discount and the bonus.")
    terms = str(given.get("payment_terms") or "") or None
    if terms and not frappe.db.exists("Payment Terms Template", terms):
        frappe.throw("Choose payment terms that exist in the back office.")
    doc: Any = frappe.get_doc("Supplier", supplier) if supplier else frappe.new_doc("Supplier")
    if not supplier:
        doc.supplier_group = frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")
    doc.update(
        {
            "supplier_name": supplier_name.strip()[:140], "mobile_no": str(given.get("mobile_no") or "")[:30], "email_id": email, "payment_terms": terms,
            "pharmacy_discount_pct": discount, "bonus_buy_qty": int(buy), "bonus_free_qty": int(free),
            "distributor_code": str(given.get("distributor_code") or "")[:140], "distributor_account_no": str(given.get("distributor_account_no") or "")[:140],
        }
    )
    doc.save(ignore_permissions=True)
    log_audit_event(action="supplier_saved", reference_doctype="Supplier", reference_name=str(doc.name), after_data=given)
    return {"name": str(doc.name)}


def save_supplier_price(supplier: str, item_code: str, rate: float) -> dict[str, str]:
    """What a supplier charges for an item, for comparing suppliers and filling in orders (PUR-01, PUR-04)."""
    import frappe
    from frappe.utils import nowdate

    require_role(MANAGEMENT_ROLES + ("Pharmacy Inventory Manager",))
    price = _amount(rate, "price")
    if not frappe.db.exists("Supplier", supplier) or not frappe.db.exists("Item", item_code):
        frappe.throw("Choose a supplier and an item.")
    price_list = frappe.db.get_single_value("Buying Settings", "buying_price_list") or "Standard Buying"
    known = frappe.db.get_value("Item Price", {"item_code": item_code, "supplier": supplier, "buying": 1, "price_list": price_list}, "name")
    doc: Any = frappe.get_doc("Item Price", str(known)) if known else frappe.new_doc("Item Price")
    before = doc.get("price_list_rate")
    doc.update({"item_code": item_code, "supplier": supplier, "price_list": price_list, "buying": 1, "price_list_rate": price, "valid_from": doc.get("valid_from") or nowdate()})
    doc.save(ignore_permissions=True)
    log_audit_event(action="supplier_price_saved", reference_doctype="Item Price", reference_name=str(doc.name), before_data={"rate": before}, after_data={"rate": price})
    return {"name": str(doc.name)}


def list_purchase_orders(company: str, status: str = "open") -> list[dict[str, Any]]:
    import frappe

    require_role(STOCK_READERS)
    assert_company_access(company)
    filters: dict[str, Any] = {"company": company, "docstatus": ["<", 2]}
    if status == "open":
        filters["status"] = ["not in", ["Completed", "Closed", "Cancelled"]]
    orders = frappe.get_all(
        "Purchase Order", filters=filters, order_by="creation desc", limit=200,
        fields=["name", "supplier", "transaction_date", "schedule_date", "status", "docstatus", "grand_total", "per_received", "distributor_reference", "sent_to_supplier_at", "set_warehouse"],
    )
    lines: dict[str, list] = {}
    for r in frappe.get_all(
        "Purchase Order Item", filters={"parent": ["in", [o["name"] for o in orders] or [""]]}, fields=["parent", "item_code", "item_name", "qty", "received_qty", "rate", "bonus_qty"], order_by="idx"
    ):
        lines.setdefault(r.pop("parent"), []).append(r)
    return [{**o, "items": lines.get(o["name"], [])} for o in orders]


def order_line_terms(qty: float, rate: float, discount_pct: float, buy: int, free: int) -> dict[str, float]:
    """The supplier's usual discount and bonus on one order line."""
    return {"rate": round(rate * (1 - discount_pct / 100), 4), "bonus_qty": float(math.floor(qty / buy) * free) if buy and free else 0.0}


def create_purchase_order(company: str, warehouse: str, supplier: str, items_json: str | list, schedule_date: str | None = None) -> dict[str, Any]:
    """An order typed by hand (PUR-02), priced from the supplier's list, discount and bonus."""
    import frappe
    from frappe.utils import add_days, getdate, nowdate
    from nexus_pharmacy.api.transfers import _assert_transfer_role, _check_supplier, _lines

    _assert_transfer_role()
    assert_warehouse_access(warehouse, company)
    _check_supplier(supplier)
    lines = _lines(items_json)
    terms = frappe.db.get_value("Supplier", supplier, ["pharmacy_discount_pct", "bonus_buy_qty", "bonus_free_qty"], as_dict=True) or {}
    needed = str(getdate(schedule_date)) if schedule_date else add_days(nowdate(), 3)
    rows = []
    for line in lines:
        price = line.get("rate")
        listed = price in (None, "")
        rate = float(frappe.db.get_value("Item Price", {"item_code": line["item_code"], "supplier": supplier, "buying": 1}, "price_list_rate") or 0) if listed else _amount(price, "price", True)
        agreed = order_line_terms(line["qty"], rate, float(terms.get("pharmacy_discount_pct") or 0) if listed else 0.0, int(terms.get("bonus_buy_qty") or 0), int(terms.get("bonus_free_qty") or 0))
        rows.append({"item_code": line["item_code"], "qty": line["qty"], "warehouse": warehouse, "schedule_date": needed, **agreed})
    doc = frappe.get_doc({"doctype": "Purchase Order", "company": company, "supplier": supplier, "schedule_date": needed, "set_warehouse": warehouse, "items": rows})
    doc.insert(ignore_permissions=True)
    log_audit_event(action="purchase_order_created", reference_doctype="Purchase Order", reference_name=str(doc.name), after_data={"supplier": supplier, "lines": len(rows)})
    return {"purchase_order": doc.name, "grand_total": float(doc.get("grand_total") or 0)}


def approve_purchase_order(name: str) -> dict[str, str]:
    """A manager approves a draft order. Only then can it be sent to the supplier and received."""
    import frappe

    person = require_role(MANAGEMENT_ROLES)
    doc: Any = frappe.get_doc("Purchase Order", name, for_update=True)
    assert_company_access(str(doc.get("company") or ""))
    if doc.docstatus != 0:
        frappe.throw("Only a draft order can be approved.")
    doc.flags.ignore_permissions = True
    doc.submit()
    log_audit_event(action="purchase_order_approved", reference_doctype="Purchase Order", reference_name=name, after_data={"by": person, "total": float(doc.grand_total or 0)})
    return {"name": name, "status": str(doc.status)}


TRANSFER_REQUESTS = """SELECT m.name, m.transaction_date AS day, m.set_from_warehouse AS from_place, m.set_warehouse AS to_place, m.docstatus, i.item_code, i.item_name, i.qty
    FROM `tabMaterial Request` m JOIN `tabMaterial Request Item` i ON i.parent = m.name
    WHERE m.company = %(company)s AND m.material_request_type = 'Material Transfer' AND m.docstatus < 2
      AND COALESCE(m.status, '') NOT IN ('Stopped', 'Cancelled', 'Transferred') ORDER BY m.creation DESC, i.idx LIMIT 500"""


def list_transfer_requests(company: str) -> list[dict[str, Any]]:
    """What branches asked each other for (BR-02)."""
    import frappe
    from nexus_pharmacy.api.security import permitted_values

    person = require_role(STOCK_READERS + PHARMACIST_ROLES)
    assert_company_access(company)
    mine = permitted_values(person, "Warehouse")
    rows = [dict(r) for r in frappe.db.sql(TRANSFER_REQUESTS, {"company": company}, as_dict=True)]
    return [r for r in rows if not mine or r["from_place"] in mine or r["to_place"] in mine]


def read_supplier_invoice(company: str, file_b64: str, filename: str) -> dict[str, Any]:
    """Read a supplier's XRechnung or ZUGFeRD file and keep it in the archive (CMP-EU-02)."""
    import base64
    import binascii

    import frappe
    from nexus_pharmacy.api.security import validate_service_url

    require_role(STOCK_READERS)
    assert_company_access(company)
    if len(file_b64 or "") > 7_000_000:
        frappe.throw("The file is larger than 5 MB.")
    try:
        raw = base64.b64decode(file_b64, validate=True)
    except (binascii.Error, ValueError):
        frappe.throw("The file can't be read.")
        return {}
    pdf = filename.lower().endswith(".pdf")
    text = "" if pdf else raw.decode("utf-8", errors="replace")
    zugferd = pdf or "CrossIndustryInvoice" in text
    body: dict[str, Any] = {"tenant_id": company, **({"pdf_base64": file_b64} if pdf else {"xml": text})}
    base = validate_service_url(os.getenv("EU_SERVICE_URL", "http://eu-service:8040"))
    try:
        resp = requests.post(f"{base}/api/v1/eu/{'zugferd' if zugferd else 'xrechnung'}/parse", json=body, headers=service_headers(), timeout=15)
        got = resp.json()
    except (requests.RequestException, ValueError):
        frappe.throw("The e-invoice service can't be reached. Try again later.")
        return {}
    if not resp.ok:
        frappe.throw(f"This isn't an e-invoice that can be read: {str(got.get('detail') or '')[:200]}")
    total = got.get("grand_total") if zugferd else got.get("payable_amount")
    return {"invoice_id": got.get("invoice_id") or "", "supplier": got.get("supplier_name") or "", "issue_date": got.get("issue_date") or "", "total": float(total or 0), "currency": got.get("currency") or "EUR"}


# Insurance claims (INS-03..05)
CLAIMS = """SELECT c.name, DATE(c.creation) AS day, c.status, c.pos_invoice, c.contract, k.insurer_name, c.insurer_share, c.patient_share, c.member_card_no,
        c.prior_auth_status, c.paid_amount, c.paid_on, c.payment_reference, c.insurer_claim_no, c.rejection_reason, c.resubmission_count
    FROM `tabInsurance Claim` c JOIN `tabInsurance Contract` k ON k.name = c.contract
    WHERE c.company = %(company)s AND (%(status)s IS NULL OR c.status = %(status)s) ORDER BY c.creation DESC LIMIT 500"""


def list_claims(company: str, status: str | None = None) -> list[dict[str, Any]]:
    import frappe

    require_role(CLAIM_READERS)
    assert_company_access(company)
    return [dict(r) for r in frappe.db.sql(CLAIMS, {"company": company, "status": status or None}, as_dict=True)]


def _claim(name: str) -> Any:
    import frappe

    doc = frappe.get_doc("Insurance Claim", name, for_update=True)
    assert_company_access(str(doc.get("company") or ""))
    return doc


def decide_claim(claim_name: str, decision: str, reason: str = "", insurer_claim_no: str = "") -> dict[str, str]:
    """Write down the insurer's answer to a claim or to a request for prior approval."""
    import frappe

    require_role(CLAIM_ROLES)
    doc = _claim(claim_name)
    if decision in ("Prior Approved", "Prior Refused"):
        doc.set("prior_auth_status", "Approved" if decision == "Prior Approved" else "Refused")
    elif decision in ("Approved", "Rejected"):
        if doc.get("status") not in ("Submitted", "Resubmitted", "Approved"):
            frappe.throw(f"A claim that is {doc.get('status')} can't be {decision.lower()}.")
        doc.set("status", decision)
    else:
        frappe.throw("Unknown decision.")
    if decision in ("Rejected", "Prior Refused"):
        if not reason.strip():
            frappe.throw("Write down why the insurer refused.")
        doc.set("rejection_reason", f"{doc.get('rejection_reason') or ''}\n{reason.strip()}".strip()[:2000])
    if insurer_claim_no.strip():
        doc.set("insurer_claim_no", insurer_claim_no.strip()[:140])
    doc.save(ignore_permissions=True)
    log_audit_event(action="claim_decided", reference_doctype="Insurance Claim", reference_name=claim_name, after_data={"decision": decision, "reason": reason[:300]})
    return {"name": claim_name, "status": str(doc.get("status")), "prior_auth_status": str(doc.get("prior_auth_status") or "")}


def match_claim_payment(company: str, payment_reference: str, lines_json: str | list, mode: str, paid_on: str | None = None) -> dict[str, Any]:
    """An insurer paid several claims at once: match the money to each claim and book it (INS-03, INS-05)."""
    import frappe
    from frappe.utils import getdate, nowdate

    require_role(CLAIM_ROLES)
    assert_company_access(company)
    reference = (payment_reference or "").strip()[:140]
    lines = _load(lines_json) or []
    if not reference or not lines or len(lines) > 500 or len({x.get("claim") for x in lines}) != len(lines):
        frappe.throw("Enter the insurer's payment number and each claim once.")
    if mode in ("Insurance Share", "Customer Credit"):
        frappe.throw("Choose the account the insurer paid into.")
    day, total, short = str(getdate(paid_on)) if paid_on else nowdate(), 0.0, []
    for line in lines:
        doc, paid = _claim(str(line.get("claim"))), _amount(line.get("amount"))
        if doc.get("company") != company or doc.get("status") not in ("Submitted", "Resubmitted", "Approved"):
            frappe.throw(f"Claim {doc.name} is {doc.get('status')} and can't be paid.")
        due = float(doc.get("insurer_share") or 0)
        if paid > due + 0.01:
            frappe.throw(f"Claim {doc.name} is for {due:.2f}, less than the {paid:.2f} entered.")
        doc.update({"status": "Paid", "paid_amount": paid, "paid_on": day, "payment_reference": reference})
        doc.save(ignore_permissions=True)
        total = round(total + paid, 2)
        if paid < due - 0.01:
            short.append({"claim": doc.name, "short_by": round(due - paid, 2)})
    entry = _journal(company, day, _mode_account(mode, company), _mode_account("Insurance Share", company), total, f"Insurer payment {reference}", "Insurer Payment")
    log_audit_event(action="claim_payment_matched", reference_doctype="Journal Entry", reference_name=entry, after_data={"reference": reference, "claims": len(lines), "total": total, "short": short})
    return {"journal_entry": entry, "total": total, "claims": len(lines), "short": short}


def _saudi_get(company: str, path: str) -> dict[str, Any]:
    from nexus_pharmacy.api.insurance import _saudi_url

    try:
        resp = requests.get(f"{_saudi_url(company)}{path}", params={"tenant_id": company}, headers=service_headers(), timeout=12)
        return resp.json() if resp.ok else {"status": "unknown"}
    except (requests.RequestException, ValueError):
        return {"status": "unreachable"}


def get_nphies_status(claim_name: str) -> dict[str, Any]:
    """What became of a claim sent to NPHIES (INS-03)."""
    import frappe

    require_role(CLAIM_ROLES)
    company = assert_company_access(str(frappe.db.get_value("Insurance Claim", claim_name, "company") or ""))
    row = frappe.db.get_value(
        "Compliance Message Queue", {"message_type": "NPHIES", "reference_name": claim_name}, ["status", "authority_status", "error_message", "response_json", "payload_json"], as_dict=True, order_by="creation desc"
    )
    if not row:
        return {"queue_status": "", "message": "This claim was not sent to NPHIES yet."}
    from urllib.parse import quote

    ref = json.loads(row["payload_json"] or "{}").get("claim_ref") or claim_name
    return {
        "queue_status": row["status"], "test_only": row["authority_status"] == "Test only", "message": row["error_message"] or "",
        "service": _saudi_get(company, f"/api/v1/nphies/claims/{quote(str(ref), safe='')}/status") if row["status"] == "Accepted" else None,
    }


# One item (CAT-02..04, STK-04, STK-06)
def get_item_card(company: str, item_code: str) -> dict[str, Any]:
    """Sales per week, stock in each branch, batches, prices over time and what each supplier asks."""
    import frappe
    from frappe.utils import getdate

    person = require_role(STAFF_ROLES + STOCK_ROLES)
    assert_company_access(company)
    today = getdate() or date.today()
    p = {"company": company, "item": item_code, "from_date": today - timedelta(days=83), "today": today}
    weekly = [0.0] * 12
    for r in frappe.db.sql(ITEM_SALES, p, as_dict=True):
        weekly[min(11, max(0, 11 - int(r["days_ago"]) // 7))] += float(r["qty"] or 0)
    office = _has_role(person, STOCK_READERS)
    return {
        "weekly_sales": [round(x, 2) for x in weekly],
        "stock": [dict(r) for r in frappe.db.sql(ITEM_STOCK, p, as_dict=True)],
        "batches": [dict(r) for r in frappe.db.sql(ITEM_BATCHES, p, as_dict=True)],
        "prices": frappe.get_all("Drug Price History", filters={"item_code": item_code}, fields=["effective_date", "old_price", "new_price", "change_pct"], order_by="creation desc", limit=20),
        "suppliers": frappe.get_all("Item Price", filters={"item_code": item_code, "buying": 1}, fields=["supplier", "price_list_rate", "currency"], order_by="price_list_rate", limit=20) if office else [],
    }


ITEM_SALES = """SELECT DATEDIFF(%(today)s, pi.posting_date) AS days_ago, SUM(pii.stock_qty) AS qty FROM `tabPOS Invoice Item` pii
    JOIN `tabPOS Invoice` pi ON pi.name = pii.parent WHERE pi.company = %(company)s AND pi.docstatus = 1 AND pii.item_code = %(item)s
      AND pi.posting_date >= %(from_date)s GROUP BY pi.posting_date"""
ITEM_STOCK = """SELECT w.name AS warehouse, COALESCE(b.actual_qty, 0) AS qty, r.warehouse_reorder_level AS min_qty, r.warehouse_reorder_qty AS order_qty
    FROM `tabWarehouse` w LEFT JOIN `tabBin` b ON b.warehouse = w.name AND b.item_code = %(item)s
    LEFT JOIN `tabItem Reorder` r ON r.parent = %(item)s AND r.warehouse = w.name
    WHERE w.company = %(company)s AND w.is_group = 0 AND w.disabled = 0 AND (b.name IS NOT NULL OR r.name IS NOT NULL) ORDER BY w.name"""
ITEM_BATCHES = """SELECT sbe.batch_no, sbe.warehouse, SUM(sbe.qty) AS qty, b.expiry_date FROM `tabSerial and Batch Entry` sbe
    JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent JOIN `tabBatch` b ON b.name = sbe.batch_no
    WHERE sbb.company = %(company)s AND sbb.item_code = %(item)s AND sbb.docstatus = 1 AND sbb.is_cancelled = 0 AND sbb.voucher_type != 'POS Invoice'
    GROUP BY sbe.batch_no, sbe.warehouse, b.expiry_date HAVING SUM(sbe.qty) > 0 ORDER BY b.expiry_date"""


ITEM_FIELDS = ("brand_name_ar", "brand_name_en", "generic_scientific_name", "dosage_form", "route_of_administration", "pack_size_description", "drug_registration_no",
               "egs_gs1_item_code", "atc_code", "storage_condition", "is_rx_only", "controlled_drug_schedule", "shelf_location")


def save_item(company: str, item_code: str, values_json: str | dict) -> dict[str, Any]:
    """Add an item or change its details (CAT-02). A changed price goes into the price history like an imported one."""
    import frappe
    from nexus_pharmacy.api.catalog_import import _apply_price_update_batch, row_problem

    person = require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    given = _load(values_json) or {}
    code = (item_code or "").strip()
    known = frappe.db.exists("Item", code)
    name = str(given.get("brand_name_en") or (frappe.db.get_value("Item", code, "item_name") if known else "") or "").strip()
    if not code or not name:
        frappe.throw("Enter the item's code and name.")
    if given.get("price") not in (None, ""):
        row = {
            "item_code": code, "brand_name_en": name, "brand_name_ar": str(given.get("brand_name_ar") or name), "generic_name": str(given.get("generic_scientific_name") or ""),
            "dosage_form": str(given.get("dosage_form") or ""), "pack_size": str(given.get("pack_size_description") or ""), "gtin": str(given.get("barcode") or ""),
            "egs_code": str(given.get("egs_gs1_item_code") or ""), "registration_no": str(given.get("drug_registration_no") or ""), "regulated_price": _amount(given["price"], "price"),
            "vat_rate": 0, "is_rx_only": as_bool(given.get("is_rx_only")), "controlled_schedule": str(given.get("controlled_drug_schedule") or "None"),
            "storage_condition": str(given.get("storage_condition") or "Room Temperature (15-25C)"),
        }
        if problem := row_problem(row):
            frappe.throw(problem)
        batch = frappe.get_doc(
            {"doctype": "Price Update Import Batch", "company": company, "source_name": f"Item screen, {person}"[:140], "status": "Previewed", "total_rows": 1, "preview_json": json.dumps({"rows": [row]}, ensure_ascii=False)}
        ).insert(ignore_permissions=True)
        _apply_price_update_batch(str(batch.name))
    elif not known:
        frappe.throw("Enter the price of the new item.")
    doc: Any = frappe.get_doc("Item", code)
    before = {k: doc.get(k) for k in ITEM_FIELDS}
    doc.update({k: given[k] for k in ITEM_FIELDS if k in given})
    if "brand_name_en" in given:
        doc.item_name = name
    barcode = str(given.get("barcode") or "").strip()
    if barcode and barcode not in [b.barcode for b in doc.get("barcodes") or []]:
        doc.append("barcodes", {"barcode": barcode})
    place = str(given.get("warehouse") or "")
    if place and given.get("min_qty") not in (None, ""):
        assert_warehouse_access(place, company)
        level, order = _amount(given["min_qty"], "minimum", True), _amount(given.get("order_qty") or 0, "order quantity", True)
        line = next((r for r in doc.get("reorder_levels") or [] if r.warehouse == place), None) or doc.append("reorder_levels", {"warehouse": place, "material_request_type": "Purchase"})
        line.update({"warehouse_reorder_level": level, "warehouse_reorder_qty": order or max(1.0, level)})
    doc.save(ignore_permissions=True)
    log_audit_event(action="item_saved", reference_doctype="Item", reference_name=code, before_data=before, after_data=given)
    return {"item_code": code, "created": not known}


ADJUST_REASONS = {"Damage": -1, "Expiry": -1, "Theft": -1, "Sample": -1, "Found": 1}


def adjust_stock(company: str, warehouse: str, item_code: str, batch_no: str, qty: float, reason: str, approver_user: str, pin: str) -> dict[str, Any]:
    """Take damaged, expired, stolen or sample goods off stock, or add found ones, approved by a second person's PIN (STK-06)."""
    import frappe

    require_role(STOCK_ROLES)
    assert_warehouse_access(warehouse, company)
    assert_company_access(company, approver_user)
    if reason not in ADJUST_REASONS:
        frappe.throw(f"Choose a reason: {', '.join(ADJUST_REASONS)}.")
    amount = _amount(qty, "quantity")
    if frappe.db.get_value("Batch", batch_no, "item") != item_code:
        frappe.throw("Choose one of the item's batches.")
    verify_second_user_pin(approver_user, pin, "stock_adjustment")
    out = ADJUST_REASONS[reason] < 0
    row: dict[str, Any] = {"item_code": item_code, "batch_no": batch_no, "use_serial_batch_fields": 1, "qty": amount, "s_warehouse" if out else "t_warehouse": warehouse}
    if not out:
        rate = float(frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "valuation_rate") or 0)
        row.update({"basic_rate": rate, "set_basic_rate_manually": 1, "allow_zero_valuation_rate": int(not rate)})
    doc = frappe.get_doc(
        {"doctype": "Stock Entry", "stock_entry_type": "Material Issue" if out else "Material Receipt", "company": company, "items": [row], "adjustment_reason_code": reason, "approved_by_pin_user": approver_user}
    )
    doc.insert(ignore_permissions=True)
    doc.submit()
    log_audit_event(action="stock_adjusted", reference_doctype="Stock Entry", reference_name=str(doc.name), after_data={"item": item_code, "batch": batch_no, "qty": amount, "reason": reason, "approved_by": approver_user})
    return {"stock_entry": doc.name}


# One customer (CUS-01, CUS-04, AI-CUS-01)
CUSTOMER_FIGURES = """SELECT COUNT(*) AS visits, ROUND(SUM(pi.base_grand_total), 2) AS spend, MAX(pi.posting_date) AS last_visit FROM `tabPOS Invoice` pi
    WHERE pi.company = %(company)s AND pi.customer = %(customer)s AND pi.docstatus = 1 AND pi.is_return = 0"""


def _customer_of(person: str, company: str, customer: str) -> Any:
    """Customers are shared records, so someone limited to one company only opens those who bought from it or were never served."""
    import frappe

    assert_company_access(company)
    row = frappe.db.get_value("Customer", customer, "*", as_dict=True)
    if not row or row.get("is_anonymized"):
        frappe.throw("This customer was not found.")
    if permitted_companies(person) is not None:
        served = {str(x) for x in frappe.get_all("POS Invoice", filters={"customer": customer, "docstatus": 1}, distinct=True, pluck="company")}
        if served and company not in served:
            frappe.throw("This customer was not found.")
    return row


def get_customer_profile(company: str, customer: str) -> dict[str, Any]:
    import frappe
    from frappe.utils import getdate

    person = require_role(STAFF_ROLES)
    row = _customer_of(person, company, customer)
    f = frappe.db.sql(CUSTOMER_FIGURES, {"company": company, "customer": customer}, as_dict=True)[0]
    days = (getdate() - getdate(f["last_visit"])).days if f["last_visit"] else None
    visits = int(f["visits"] or 0)
    segment = "New" if visits <= 1 else "Lost" if days is not None and days > 180 else "At risk" if days is not None and days > 60 else "Loyal" if visits >= 12 else "Regular"
    health = _has_role(person, PHI_ALLOWED_ROLES)
    return {
        "name": customer, "customer_name": row["customer_name"], "phone": row.get("mobile_no") or "", "national_id": mask_sensitive_value(row.get("national_id_optional")),
        "address": row.get("delivery_address_text") or "", "insurance_contract": row.get("insurance_contract") or "", "member_card_no": mask_sensitive_value(row.get("insurance_member_card_no")),
        "visits": visits, "spend": float(f["spend"] or 0), "last_visit": str(f["last_visit"] or ""), "segment": segment,
        "notes": (row.get("pharmacy_notes") or "") if health else None,
        "consents": frappe.get_all("Customer Consent", filters={"customer": customer}, fields=["purpose", "status", "channel", "language", "wording_version", "recorded_at"], order_by="recorded_at desc", limit=50),
    }


def save_customer_details(company: str, customer: str, values_json: str | dict) -> dict[str, bool]:
    """National ID, address, insurance card and, for pharmacists, notes. A masked number sent back unchanged is left alone."""
    import frappe

    person = require_role(STAFF_ROLES)
    row = _customer_of(person, company, customer)
    given = _load(values_json) or {}
    fields = {"national_id": ("national_id_optional", 30), "address": ("delivery_address_text", 500), "insurance_contract": ("insurance_contract", 140), "member_card_no": ("insurance_member_card_no", 60)}
    if _has_role(person, PHI_ALLOWED_ROLES):
        fields["notes"] = ("pharmacy_notes", 1000)
    values = {}
    for key, (field, longest) in fields.items():
        if key in given and "*" not in str(given[key] or "") and "•" not in str(given[key] or ""):
            values[field] = str(given[key] or "").strip()[:longest] or None
    if values.get("insurance_contract"):
        _belongs("Insurance Contract", str(values["insurance_contract"]), company)
    if values:
        frappe.db.set_value("Customer", customer, values)
        log_audit_event(action="customer_details_saved", reference_doctype="Customer", reference_name=customer, after_data={"fields": sorted(k for k in values if values[k] != row.get(k))})
    return {"saved": bool(values)}


# Privacy and authority records (CMP-SA-03, DP-06, DP-07, DP-10)
def get_privacy_records(company: str) -> dict[str, Any]:
    import frappe

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    country = str(frappe.db.get_value("Company", company, "country_pack") or "Egypt")
    return {
        "country_pack": country,
        "breaches": frappe.get_all(
            "Privacy Breach Incident", filters={"company": company}, order_by="detected_at desc", limit=100,
            fields=["name", "title", "status", "detected_at", "deadline_72h", "affected_records_estimate", "summary", "authority_notified_at", "subjects_notified_at"],
        ),
        "register": frappe.get_all(
            "Data Processing Activity", filters={"company": company}, limit=200,
            fields=["name", "activity_name", "purpose", "legal_basis", "data_categories", "contains_health_data", "recipients", "retention_period", "cross_border_transfer", "dpia_status"],
        ),
        "retention": frappe.get_all("Data Retention Policy", filters={"country_pack": country}, fields=["record_type", "retention_years", "auto_anonymize_enabled", "legal_basis_note"]),
    }


def save_breach(company: str, title: str = "", summary: str = "", affected: int = 0, detected_at: str | None = None, name: str | None = None, step: str = "") -> dict[str, Any]:
    """Open a data-breach incident, which starts the 72 hours, or write down that a notice went out (DP-07)."""
    import frappe
    from frappe.utils import add_to_date, get_datetime, now_datetime

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    now = now_datetime()
    if name:
        doc: Any = frappe.get_doc("Privacy Breach Incident", _belongs("Privacy Breach Incident", name, company), for_update=True)
        if step == "authority":
            doc.update({"authority_notified_at": now, "status": "Authority Notified"})
        elif step == "subjects":
            doc.subjects_notified_at = now
        elif step == "closed":
            doc.status = "Closed"
        else:
            frappe.throw("Unknown step.")
        doc.save(ignore_permissions=True)
    else:
        found = get_datetime(detected_at) if detected_at else now
        if not title.strip() or not summary.strip() or found > now or not 0 <= int(affected or 0) < 10**8:
            frappe.throw("Fill in what happened, when, and about how many people it affects.")
        doc = frappe.get_doc(
            {
                "doctype": "Privacy Breach Incident", "company": company, "title": title.strip()[:140], "summary": summary.strip()[:5000], "detected_at": found,
                "deadline_72h": add_to_date(found, hours=72), "status": "Detected", "affected_records_estimate": int(affected or 0),
            }
        )
        doc.insert(ignore_permissions=True)
    log_audit_event(action="breach_saved", reference_doctype="Privacy Breach Incident", reference_name=str(doc.name), after_data={"step": step or "opened"})
    return {"name": doc.name, "status": doc.status, "deadline_72h": str(doc.deadline_72h)}


LEGAL_BASES = ("Explicit Consent", "Legal Obligation", "Contract Performance", "Vital Interest")


def save_processing_activity(company: str, values_json: str | dict) -> dict[str, str]:
    """One line of the register of what personal data is used for (DP-10)."""
    import frappe

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    given = _load(values_json) or {}
    text = {k: str(given.get(k) or "").strip()[:1000] for k in ("activity_name", "purpose", "data_categories", "recipients", "retention_period")}
    if not text["activity_name"] or not text["purpose"] or given.get("legal_basis") not in LEGAL_BASES:
        frappe.throw("Fill in the activity, its purpose and its legal basis.")
    doc = frappe.get_doc(
        {
            "doctype": "Data Processing Activity", "company": company, **text, "activity_name": text["activity_name"][:140], "retention_period": text["retention_period"][:140],
            "legal_basis": given["legal_basis"], "contains_health_data": int(as_bool(given.get("contains_health_data"))), "cross_border_transfer": int(as_bool(given.get("cross_border_transfer"))),
        }
    )
    doc.insert(ignore_permissions=True)
    return {"name": str(doc.name)}


def list_shortage_notices(company: str) -> list[dict[str, Any]]:
    import frappe

    require_role(STOCK_READERS + PHARMACIST_ROLES)
    assert_company_access(company)
    return frappe.get_all(
        "Drug Shortage Notice", filters={"company": company}, order_by="creation desc", limit=200,
        fields=["name", "item_code", "sfda_code", "expected_date", "reason", "lead_days", "meets_rule", "service_status"],
    )


def file_shortage_notice(company: str, item_code: str, expected_date: str, reason: str, sfda_code: str = "") -> dict[str, Any]:
    """Tell SFDA that a medicine will run out, six months ahead where possible (CMP-SA-03)."""
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.insurance import _saudi_url

    require_role(STOCK_ROLES + PHARMACIST_ROLES)
    assert_company_access(company)
    day = getdate(expected_date)
    if not day or not reason.strip() or not frappe.db.exists("Item", item_code):
        frappe.throw("Choose the item, the day it runs out, and the reason.")
    code = sfda_code.strip() or str(frappe.db.get_value("Item", item_code, "drug_registration_no") or "")
    lead = (day - getdate()).days
    status = "not_sent"
    if frappe.db.get_value("Company", company, "country_pack") == "Saudi Arabia":
        body = {"tenant_id": company, "item_code": item_code, "sfda_code": code, "expected_interruption_date": str(day), "reason": reason.strip()[:500]}
        try:
            resp = requests.post(f"{_saudi_url(company)}/api/v1/sfda/shortage-notices", json=body, headers=service_headers(), timeout=12)
            status = str(resp.json().get("status") or "recorded") if resp.ok else "refused"
        except (requests.RequestException, ValueError):
            status = "unreachable"
    doc = frappe.get_doc(
        {
            "doctype": "Drug Shortage Notice", "company": company, "item_code": item_code, "sfda_code": code[:140], "expected_date": str(day), "reason": reason.strip()[:500],
            "lead_days": lead, "meets_rule": int(lead >= 180), "service_status": status[:140],
        }
    )
    doc.insert(ignore_permissions=True)
    log_audit_event(action="shortage_notice_filed", reference_doctype="Drug Shortage Notice", reference_name=str(doc.name), after_data={"item": item_code, "status": status})
    return {"name": doc.name, "lead_days": lead, "meets_rule": lead >= 180, "service_status": status}


# Delivery areas (DEL-04)
def list_delivery_zones(company: str) -> list[dict[str, Any]]:
    import frappe

    require_role(STAFF_ROLES)
    assert_company_access(company)
    return frappe.get_all(
        "Delivery Zone", filters={"company": company}, order_by="zone_name",
        fields=["name", "zone_name", "branch_warehouse", "delivery_fee", "free_delivery_threshold", "eta_minutes", "distance_km", "active"],
    )


def save_delivery_zone(company: str, branch_warehouse: str, zone_name: str, values_json: str | dict, name: str | None = None) -> dict[str, str]:
    import frappe

    require_role(MANAGEMENT_ROLES)
    assert_warehouse_access(branch_warehouse, company)
    given = _load(values_json) or {}
    if not zone_name.strip():
        frappe.throw("Enter the area's name.")
    doc: Any = frappe.get_doc("Delivery Zone", _belongs("Delivery Zone", name, company)) if name else frappe.new_doc("Delivery Zone")
    if not name:
        doc.update({"company": company, "branch_warehouse": branch_warehouse, "zone_name": zone_name.strip()[:140]})
    doc.update({k: _amount(given.get(k) or 0, "number", True) for k in ("delivery_fee", "free_delivery_threshold", "eta_minutes", "distance_km")})
    doc.active = int(as_bool(given.get("active", True)))
    doc.save(ignore_permissions=True)
    log_audit_event(action="delivery_zone_saved", reference_doctype="Delivery Zone", reference_name=str(doc.name), after_data=given)
    return {"name": str(doc.name)}


# Settings, people, devices and the audit log (ROLE-01, NFR-06, NFR-09)
SETTINGS = {
    "pharmacy_license_no": str, "trade_name_ar": str, "receipt_footer": str, "tax_id": str, "adjacent_retail_mode": bool, "arabic_digits": bool, "benchmark_opt_in": bool,
    "expiry_warning_days": float, "prescription_valid_days": float, "stock_adjustment_pin_threshold": float, "owner_alert_channel": str, "owner_alert_discount_pct": float, "owner_alert_cash_diff": float,
}
FIXED = ("country_pack", "subscription_plan", "ai_analytics_addon", "data_region", "default_currency")
INTEGRATIONS = {
    "WhatsApp": "WHATSAPP_ACCESS_TOKEN", "Paymob": "PAYMOB_SECRET_KEY", "Fawry": "FAWRY_SECURITY_KEY", "Moyasar": "MOYASAR_SECRET_KEY", "Tap": "TAP_SECRET_KEY",
    "Stripe": "STRIPE_SECRET_KEY", "Bosta": "BOSTA_API_KEY", "Distributor orders": "DISTRIBUTOR_API_URL", "Push notifications": "VAPID_PRIVATE_KEY",
}


def get_settings(company: str) -> dict[str, Any]:
    """Everything the settings screen shows. Only whether a key is filled in, never the key."""
    import frappe

    person = require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    row = frappe.db.get_value("Company", company, [*SETTINGS, *FIXED], as_dict=True) or {}
    staff_roles = frappe.get_all("Has Role", filters={"parenttype": "User", "role": ["in", [*STAFF_ROLES, *STOCK_ROLES, "Pharmacy Owner", "Insurance Officer", "Pharmacy Accountant", "Delivery Driver"]]}, fields=["parent", "role"])
    roles: dict[str, set[str]] = {}
    for r in staff_roles:
        roles.setdefault(r["parent"], set()).add(r["role"])
    scopes: dict[str, dict[str, list[str]]] = {}
    for r in frappe.get_all("User Permission", filters={"user": ["in", list(roles) or [""]], "allow": ["in", ["Company", "Warehouse"]]}, fields=["user", "allow", "for_value"]):
        scopes.setdefault(r["user"], {}).setdefault(r["allow"], []).append(r["for_value"])
    own = set(frappe.get_all("Warehouse", filters={"company": company}, pluck="name"))
    people = [
        {**u, "roles": sorted(roles[u["name"]]), "branches": scopes.get(u["name"], {}).get("Warehouse", [])}
        for u in frappe.get_all("User", filters={"name": ["in", list(roles) or [""]]}, fields=["name", "full_name", "enabled", "last_active", "max_cashier_discount_pct"], order_by="full_name")
        if company in (scopes.get(u["name"], {}).get("Company") or [company]) and own & set(scopes.get(u["name"], {}).get("Warehouse") or own)
    ]
    return {
        "settings": dict(row), "can_edit": _has_role(person, ("Pharmacy Owner",)), "people": people,
        "branches": frappe.get_all(
            "Warehouse", filters={"company": company, "is_group": 0}, fields=["name", "pharmacy_location_type", "branch_license_no", "delivery_fee", "disabled"], order_by="name",
        ),
        "devices": frappe.get_all("POS Device Registry", filters={"company": company}, fields=["device_code", "branch_warehouse", "pos_profile", "eta_pos_serial", "last_sync_at", "active"], order_by="device_code"),
        "integrations": [{"name": k, "ready": bool(os.getenv(v, "").strip())} for k, v in INTEGRATIONS.items()]
        + [{"name": "SMS", "ready": bool(frappe.db.get_single_value("SMS Settings", "sms_gateway_url"))}],
    }


def save_settings(company: str, values_json: str | dict) -> dict[str, Any]:
    """The owner's own settings. The plan, country pack and data region are set by whoever runs the system, in the back office."""
    import frappe

    require_role(("Pharmacy Owner",))
    assert_company_access(company)
    given = {k: v for k, v in (_load(values_json) or {}).items() if k in SETTINGS}
    clean: dict[str, Any] = {}
    for key, value in given.items():
        kind = SETTINGS[key]
        clean[key] = int(as_bool(value)) if kind is bool else _amount(value or 0, "number", True) if kind is float else str(value or "").strip()[:500]
    if clean.get("owner_alert_channel") not in (None, "Off", "WhatsApp", "SMS"):
        frappe.throw("Owner alerts go by WhatsApp, SMS or not at all.")
    if clean:
        before = frappe.db.get_value("Company", company, list(clean), as_dict=True)
        frappe.db.set_value("Company", company, clean)
        log_audit_event(action="company_settings_saved", reference_doctype="Company", reference_name=company, before_data=dict(before or {}), after_data=clean)
    return {"saved": sorted(clean)}


def list_audit_log(company: str, from_date: str | None = None, to_date: str | None = None, search: str = "") -> list[dict[str, Any]]:
    """Who did what (NFR-09). Someone limited to one company sees only what people limited to it did."""
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.reports import report_period

    person = require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    try:
        start, end = report_period(from_date, to_date, getdate() or date.today())
    except ValueError as exc:
        frappe.throw(str(exc))
        return []
    filters: list[Any] = [["creation", "between", [str(start), f"{end} 23:59:59"]]]
    if permitted_companies(person) is not None:
        filters.append(["user", "in", frappe.get_all("User Permission", filters={"allow": "Company", "for_value": company}, pluck="user") or [""]])
    like = f"%{search.strip()[:60]}%"
    return frappe.get_all(
        "Pharmacy Audit Log", filters=filters, or_filters=[["action", "like", like], ["user", "like", like], ["reference_name", "like", like]] if search.strip() else None,
        fields=["creation", "user", "action", "reference_doctype", "reference_name", "before_json", "after_json", "device_id"], order_by="creation desc", limit=300,
    )


def list_price_import_columns() -> list[str]:
    """The columns a price list or catalogue file can be matched to (CAT-06)."""
    from nexus_pharmacy.api.catalog_import import CatalogCsvRow

    require_role(MANAGEMENT_ROLES)
    return list(CatalogCsvRow.__dataclass_fields__)


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_expense_options = frappe.whitelist(methods=["POST"])(get_expense_options)
        record_expense = frappe.whitelist(methods=["POST"])(record_expense)
        receive_customer_payment = frappe.whitelist(methods=["POST"])(receive_customer_payment)
        get_financials = frappe.whitelist(methods=["POST"])(get_financials)
        list_suppliers = frappe.whitelist(methods=["POST"])(list_suppliers)
        get_supplier_ledger = frappe.whitelist(methods=["POST"])(get_supplier_ledger)
        save_supplier = frappe.whitelist(methods=["POST"])(save_supplier)
        save_supplier_price = frappe.whitelist(methods=["POST"])(save_supplier_price)
        list_purchase_orders = frappe.whitelist(methods=["POST"])(list_purchase_orders)
        create_purchase_order = frappe.whitelist(methods=["POST"])(create_purchase_order)
        approve_purchase_order = frappe.whitelist(methods=["POST"])(approve_purchase_order)
        list_transfer_requests = frappe.whitelist(methods=["POST"])(list_transfer_requests)
        read_supplier_invoice = frappe.whitelist(methods=["POST"])(read_supplier_invoice)
        list_claims = frappe.whitelist(methods=["POST"])(list_claims)
        decide_claim = frappe.whitelist(methods=["POST"])(decide_claim)
        match_claim_payment = frappe.whitelist(methods=["POST"])(match_claim_payment)
        get_nphies_status = frappe.whitelist(methods=["POST"])(get_nphies_status)
        get_item_card = frappe.whitelist(methods=["POST"])(get_item_card)
        save_item = frappe.whitelist(methods=["POST"])(save_item)
        adjust_stock = frappe.whitelist(methods=["POST"])(adjust_stock)
        get_customer_profile = frappe.whitelist(methods=["POST"])(get_customer_profile)
        save_customer_details = frappe.whitelist(methods=["POST"])(save_customer_details)
        get_privacy_records = frappe.whitelist(methods=["POST"])(get_privacy_records)
        save_breach = frappe.whitelist(methods=["POST"])(save_breach)
        save_processing_activity = frappe.whitelist(methods=["POST"])(save_processing_activity)
        list_shortage_notices = frappe.whitelist(methods=["POST"])(list_shortage_notices)
        file_shortage_notice = frappe.whitelist(methods=["POST"])(file_shortage_notice)
        list_delivery_zones = frappe.whitelist(methods=["POST"])(list_delivery_zones)
        save_delivery_zone = frappe.whitelist(methods=["POST"])(save_delivery_zone)
        get_settings = frappe.whitelist(methods=["POST"])(get_settings)
        save_settings = frappe.whitelist(methods=["POST"])(save_settings)
        list_audit_log = frappe.whitelist(methods=["POST"])(list_audit_log)
        list_price_import_columns = frappe.whitelist(methods=["POST"])(list_price_import_columns)
except ImportError:
    pass
