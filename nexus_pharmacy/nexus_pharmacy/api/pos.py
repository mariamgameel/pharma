"""POS Synchronization, Barcode Lookup, Quarantine Release, and Multi-Country Compliance Dispatch APIs."""

from __future__ import annotations

import json
import math
import os
import time
from datetime import date, datetime, timezone
from typing import cast

import requests
from nexus_pharmacy.api.eta import build_payload, device_details, original_message
from nexus_pharmacy.api.notifications import send_role_notification
from nexus_pharmacy.api.prescriptions import DEFAULT_RX_VALID_DAYS, resolve_prescription
from nexus_pharmacy.api.security import (
    STAFF_ROLES,
    TILL_CALLERS,
    assert_company_access,
    assert_pos_profile,
    flag_for_review,
    flag_unproven,
    log_audit_event,
    require_role,
    service_headers,
    till_approval,
    till_device,
    validate_service_url,
)

DISPATCH_SECONDS = 200  # a scheduled job is stopped after 300, and one message may take 60
POINT_VALUE = 0.05  # money value of one loyalty point; the till uses the same (pos-app App.tsx)


def resolve_compliance_endpoint(
    message_type: str,
    eta_url: str,
    saudi_url: str,
    eu_url: str,
) -> tuple[str, str]:
    """Route queued compliance message to the proper regional microservice endpoint."""
    mtype = (message_type or "").strip()
    if mtype == "ETA e-Receipt":
        return f"{eta_url.rstrip('/')}/api/v1/eta/receipts/submit", "eta"
    if mtype == "ETA e-Invoice":
        return f"{eta_url.rstrip('/')}/api/v1/eta/invoices/submit", "eta_b2b"
    if mtype == "ZATCA Phase 2":
        return f"{saudi_url.rstrip('/')}/api/v1/zatca/invoices/submit", "zatca"
    if mtype == "SFDA RSD":
        return f"{saudi_url.rstrip('/')}/api/v1/sfda/rsd/events", "rsd"
    if mtype == "NPHIES":
        return f"{saudi_url.rstrip('/')}/api/v1/nphies/claims", "nphies"
    if mtype == "EU FMD":
        return f"{eu_url.rstrip('/')}/api/v1/eu/fmd/decommission", "fmd"
    if mtype == "German TSE":
        return f"{eu_url.rstrip('/')}/api/v1/eu/tse/sign", "tse"
    if mtype == "XRechnung":
        return f"{eu_url.rstrip('/')}/api/v1/eu/xrechnung/generate", "xrechnung"
    if mtype == "EDA EPTTS":
        return f"{eta_url.rstrip('/')}/api/v1/eda/eptts/events", "eptts"
    return f"{eta_url.rstrip('/')}/api/v1/eta/receipts/submit", "eta"


def normalize_sale_time(created_at: str | None) -> str | None:
    """UTC time the sale was made at the till. Tax authorities count their 24h window from this, not from sync."""
    if not created_at:
        return None
    try:
        made_at = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if made_at.tzinfo is None:
        made_at = made_at.replace(tzinfo=timezone.utc)
    return min(made_at, datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_pos_opening_entry(company: str, pos_profile: str) -> str:
    """ERPNext refuses POS invoices without an open session. The till runs its own shifts, so open one if needed."""
    import frappe
    from frappe.utils import now_datetime, nowdate

    existing = frappe.db.exists("POS Opening Entry", {"pos_profile": pos_profile, "status": "Open", "docstatus": 1})
    if existing:
        return str(existing)
    modes = frappe.get_all("POS Payment Method", filters={"parent": pos_profile}, pluck="mode_of_payment")
    entry = frappe.get_doc(
        {
            "doctype": "POS Opening Entry",
            "company": company,
            "pos_profile": pos_profile,
            "user": frappe.session.user,
            "period_start_date": now_datetime(),
            "posting_date": nowdate(),
            "balance_details": [{"mode_of_payment": m, "opening_amount": 0} for m in modes],
        }
    )
    entry.insert(ignore_permissions=True)
    entry.submit()
    return entry.name or ""


def apply_till_cash_count(rows: list, opening_float: float, expected_cash: float, counted_cash: float) -> list:
    """Fill the closing's payment rows. Only cash is counted at the till; other methods close at what was taken.

    `rows` hold what the back office recorded as taken in this session, without any opening float. Cash is judged
    against that plus the float, never against the till's own figure, which is kept for comparison.
    """
    if not all(math.isfinite(v) and v >= 0 for v in (opening_float, expected_cash, counted_cash)):
        raise ValueError("opening_float, expected_cash, and counted_cash must be non-negative.")
    if not any(r["mode_of_payment"] == "Cash" for r in rows):
        rows.append({"mode_of_payment": "Cash", "expected_amount": 0})
    for r in rows:
        if r["mode_of_payment"] == "Cash":
            expected = round(opening_float + float(r.get("expected_amount") or 0), 2)
            r["opening_amount"], r["expected_amount"], r["closing_amount"] = opening_float, expected, counted_cash
        else:
            r["opening_amount"] = 0
            r["closing_amount"] = r["expected_amount"]
        r["difference"] = round(float(r["closing_amount"]) - float(r["expected_amount"]), 2)
    return rows


def sync_shift_close(payload_json: str | dict) -> dict:
    """Close the back-office session for a till shift. ERPNext deducts the sold stock at this point (POS-10, REP-04)."""
    import frappe
    from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import (
        POSClosingEntry,
        make_closing_entry_from_opening,
    )
    from frappe.utils import convert_utc_to_system_timezone

    frappe.only_for(list(TILL_CALLERS))
    payload = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
    shift_id = payload.get("shift_id")
    if not shift_id:
        frappe.throw("shift_id is required.")
    company = assert_company_access(payload.get("company"))
    assert_pos_profile(payload.get("pos_profile"), company)

    existing = frappe.db.get_value(
        "POS Closing Entry", {"till_shift_id": shift_id, "docstatus": 1}, ["name", "status", "company"], as_dict=True
    )
    if existing and existing["company"] != company:
        frappe.throw(f"The shift number {shift_id} is already in use.")
    if existing:
        if existing["status"] == "Failed":
            entry = cast(POSClosingEntry, frappe.get_doc("POS Closing Entry", existing["name"]))
            entry.flags.ignore_permissions = True
            entry.retry()
            return {"status": "synced", "closing_entry": entry.name}
        return {"status": "duplicate_ignored", "closing_entry": existing["name"]}

    def local_time(value):
        utc = normalize_sale_time(value)
        if not utc:
            return None
        return convert_utc_to_system_timezone(datetime.strptime(utc, "%Y-%m-%dT%H:%M:%SZ")).replace(tzinfo=None)

    opening = frappe.get_doc("POS Opening Entry", ensure_pos_opening_entry(payload["company"], payload["pos_profile"]))
    entry = make_closing_entry_from_opening(opening)
    rows = [
        {"mode_of_payment": r.mode_of_payment, "expected_amount": float(r.expected_amount or 0) - float(r.opening_amount or 0)}
        for r in entry.get("payment_reconciliation") or []
    ]
    till_expected = float(payload.get("expected_cash") or 0)
    rows = apply_till_cash_count(
        rows, float(payload.get("opening_float") or 0), till_expected, float(payload.get("counted_cash") or 0)
    )
    entry.set("payment_reconciliation", rows)
    # Custom fields are dynamic on Document; update() keeps the type checker happy
    entry.update(
        {
            "till_shift_id": shift_id,
            "till_cashier": payload.get("cashier"),
            "till_opened_at": local_time(payload.get("opened_at")),
            "till_closed_at": local_time(payload.get("closed_at")),
        }
    )
    entry.insert(ignore_permissions=True)
    entry.submit()

    log_audit_event(
        action="till_shift_closed",
        reference_doctype="POS Closing Entry",
        reference_name=entry.name or "",
        after_data={k: payload.get(k) for k in ("shift_id", "cashier", "opening_float", "expected_cash", "counted_cash")},
        device_id=(till_device() or {}).get("name") or payload.get("pos_device") or "",
    )
    cash = next(r for r in rows if r["mode_of_payment"] == "Cash")
    if abs(cash["expected_amount"] - till_expected) > 0.05:
        flag_for_review(
            "Cash Difference", shift_id,
            f"The till expected {till_expected:.2f} in cash; the sales recorded here add up to {cash['expected_amount']:.2f}. "
            f"{payload.get('cashier')} counted {cash['closing_amount']:.2f}.",
            "POS Closing Entry", entry.name or "", payload,
        )
    return {"status": "synced", "closing_entry": entry.name, "invoices": len(entry.get("pos_transactions") or [])}


def resolve_till_customer(name: str | None, phone: str | None) -> str:
    """Back-office customer for a till sale. Matched by phone (names repeat); created if the till added a new one."""
    import frappe

    name = (name or "").strip()
    phone = (phone or "").strip()
    if not name or name == "Walk-in Customer":
        return "Walk-in Customer"
    if phone:
        by_phone = frappe.db.get_value("Customer", {"mobile_no": phone}, "name")
        if by_phone:
            return str(by_phone)
    same_name = frappe.db.get_value("Customer", {"customer_name": name}, ["name", "mobile_no"], as_dict=True)
    if same_name and not (phone and same_name["mobile_no"]):
        return same_name["name"]
    doc = frappe.get_doc(
        {
            "doctype": "Customer",
            "customer_name": name,
            "customer_type": "Individual",
            "customer_group": "Individual" if frappe.db.exists("Customer Group", "Individual") else None,
            "territory": "All Territories",
            "mobile_no": phone or None,
        }
    )
    doc.insert(ignore_permissions=True)
    return doc.name or ""


def _list_price(item_code: str, price_list: str, today: date) -> tuple[float | None, bool]:
    """Today's list price of one stock unit, and whether it was changed in the last week (a till may still have had the old one)."""
    import frappe
    from frappe.utils import add_days, get_datetime
    from nexus_pharmacy.api.till_catalog import pick_price

    factors = dict(
        frappe.get_all("UOM Conversion Detail", {"parent": item_code, "parenttype": "Item"}, ["uom", "conversion_factor"], as_list=True)
    )
    prices = frappe.get_all(
        "Item Price",
        {"item_code": item_code, "price_list": price_list, "selling": 1, "customer": ["is", "not set"], "batch_no": ["is", "not set"]},
        ["uom", "price_list_rate", "valid_from", "valid_upto", "modified"],
    )
    price = pick_price(prices, frappe.get_cached_value("Item", item_code, "stock_uom"), {k: float(v or 0) for k, v in factors.items()}, today)
    return price, any(get_datetime(p["modified"]) >= get_datetime(add_days(today, -7)) for p in prices)


# What a till may say about a line. Everything else (warehouse, unit, account, cost...) is decided here.
_ALLOWED_SALE_ITEM_FIELDS = {
    "item_code",
    "qty",
    "rate",
    "batch_no",
    "discount_percentage",
    "gs1_serial_no",
    "fefo_override_reason",
}


def clean_sale_line(line: dict, is_return: bool) -> dict:
    """One line from the till with only the allowed fields and sane numbers. Raises ValueError otherwise."""
    row = {k: line[k] for k in _ALLOWED_SALE_ITEM_FIELDS if line.get(k) not in (None, "")}
    code = row.get("item_code")
    if not code:
        raise ValueError("A line has no item.")
    for key in ("qty", "rate", "discount_percentage"):
        row[key] = float(row.get(key) or 0)
        if not math.isfinite(row[key]):
            raise ValueError(f"Invalid number for item {code}.")
    if not row["qty"]:
        raise ValueError(f"Invalid zero quantity for item {code}.")
    if (row["qty"] < 0) != is_return:
        raise ValueError(f"A {'return' if is_return else 'sale'} can't have a quantity of {row['qty']:g} for item {code}.")
    if row["rate"] < 0:
        raise ValueError(f"Negative unit rate is not allowed for item {code}.")
    if not 0 <= row["discount_percentage"] <= 100:
        raise ValueError(f"Discount percentage must be between 0 and 100 for item {code}.")
    return row


def return_problem(lines: list[dict], sold: dict[tuple, dict], returned: dict[tuple, float]) -> str | None:
    """Why these lines can't be returned, or None. Keys are (item, batch): only what was sold, once, at the price paid."""
    asked: dict[tuple, float] = {}
    for line in lines:
        key = (line["item_code"], line.get("batch_no") or "")
        was = sold.get(key)
        if not was:
            return f"{key[0]} (batch {key[1] or '-'}) was not on the original sale."
        asked[key] = asked.get(key, 0) + abs(line["qty"])
        if asked[key] > was["qty"] - returned.get(key, 0) + 0.0001:
            return f"{key[0]}: more is being returned than is left on the original sale."
        if line["rate"] * (1 - line["discount_percentage"] / 100) > was["rate"] + 0.01:
            return f"{key[0]}: the refund is higher than the price paid."
    return None


def _original_sale(reference: str | None, company: str, rows: list[dict]) -> dict:
    """The sale a return belongs to, checked and locked so two returns can't both take the same units back."""
    import frappe

    if not reference:
        frappe.throw("A return must name the original sale.")
    name = frappe.db.get_value("POS Invoice", {"offline_client_id": reference}, "name") or reference
    sale = frappe.db.get_value(
        "POS Invoice", name, ["name", "company", "docstatus", "is_return", "grand_total", "discount_amount"], as_dict=True, for_update=True
    )
    if not sale or sale["company"] != company or sale["is_return"]:
        frappe.throw(f"The original sale {reference} was not found.")
    if sale["docstatus"] != 1:
        frappe.throw(f"The original sale {name} was voided, so it can't be returned.")

    def lines_of(names: list[str]) -> list[dict]:
        return frappe.get_all(
            "POS Invoice Item", filters={"parent": ["in", names or [""]], "parenttype": "POS Invoice"}, fields=["item_code", "batch_no", "qty", "rate"]
        )

    sold: dict[tuple, dict] = {}
    for r in lines_of([sale["name"]]):
        key = (r["item_code"], r["batch_no"] or "")
        old = sold.get(key, {"qty": 0.0, "rate": 0.0})
        sold[key] = {"qty": old["qty"] + float(r["qty"]), "rate": max(old["rate"], float(r["rate"]))}
    returned: dict[tuple, float] = {}
    earlier = frappe.get_all("POS Invoice", filters={"return_against": sale["name"], "docstatus": 1}, pluck="name")
    for r in lines_of(earlier):
        key = (r["item_code"], r["batch_no"] or "")
        returned[key] = returned.get(key, 0) + abs(float(r["qty"]))
    problem = return_problem(rows, sold, returned)
    if problem:
        frappe.throw(problem)
    return sale


def refund_discount(claimed: float, refunded: float, sale_total: float, sale_discount: float) -> float:
    """The part of a return that was paid with points and so is not refunded in money. Raises ValueError if the till's figure is off."""
    gross = refunded + claimed
    share = abs(sale_discount) / (abs(sale_total) + abs(sale_discount)) if sale_discount else 0.0
    if abs(claimed - gross * share) > 0.05:
        raise ValueError("The refund doesn't match what was paid for the original sale.")
    return round(claimed, 2)


def line_totals(doc) -> list[dict]:
    """Each line with its VAT, before the value of any loyalty points. Adds up to what patient and insurer pay together."""
    vat: dict[str, float] = {}
    for tax in doc.taxes:
        if tax.included_in_print_rate:
            continue
        for item, (_rate, amount) in json.loads(tax.item_wise_tax_detail or "{}").items():
            vat[item] = vat.get(item, 0) + float(amount or 0)
    net: dict[str, float] = {}
    for row in doc.items:
        net[row.item_code] = net.get(row.item_code, 0) + float(row.net_amount or 0)
    grand = float(doc.grand_total or 0)
    scale = (grand + float(doc.discount_amount or 0)) / grand if grand else 1.0
    out = []
    for row in doc.items:
        amount = float(row.net_amount or 0)
        amount += vat.get(row.item_code, 0) * (amount / net[row.item_code] if net[row.item_code] else 0)
        out.append({"item_code": row.item_code, "amount": round(amount * scale, 2)})
    return out


def _record_insurance_claim(doc, payload: dict) -> list[str]:
    """Open the claim for what the contract covers, not for what the till says. Returns anything a manager should look at."""
    import frappe
    from nexus_pharmacy.api.insurance import contract_split

    claimed = float(payload.get("insurer_share") or 0)
    name = payload.get("insurance_contract")
    if claimed <= 0:
        return []
    if not name:
        return [f"The insurer was charged {claimed:.2f}, but no contract was chosen."]
    contract = frappe.get_doc("Insurance Contract", name, for_update=True)
    if not contract.get("active") or contract.company != doc.company:
        frappe.throw(f"Insurance Contract '{name}' is inactive or does not belong to {doc.company}.")
    split = contract_split(contract, line_totals(doc))
    share = min(claimed, split["insurer_share"])
    problems = []
    if claimed > split["insurer_share"] + 0.05 * max(1, len(doc.items)):
        problems.append(f"The till charged the insurer {claimed:.2f}; the contract covers {split['insurer_share']:.2f}.")
    if any(line["requires_prior_auth"] for line in split["lines"]) and not payload.get("insurance_approval_no"):
        problems.append("The contract asks for an approval number, and none was given.")
    limit = float(str(contract.get("credit_limit") or 0))
    if limit > 0:
        open_claims = frappe.db.sql(
            """SELECT COALESCE(SUM(insurer_share), 0) FROM `tabInsurance Claim`
            WHERE contract = %s AND status IN ('Draft', 'Submitted', 'Approved', 'Resubmitted')""",
            contract.name,
        )[0][0]
        if float(open_claims) + share > limit:
            problems.append(f"The insurer's credit limit of {limit:.2f} is passed.")
    if share > 0:
        frappe.get_doc(
            {
                "doctype": "Insurance Claim",
                "company": doc.company,
                "contract": contract.name,
                "pos_invoice": doc.name,
                "patient": doc.get("customer"),
                "member_card_no": str(payload.get("member_card_no") or "")[:140],
                "approval_no": str(payload.get("insurance_approval_no") or "")[:140],
                "patient_share": round(sum(x["amount"] for x in split["lines"]) - share, 2),
                "insurer_share": round(share, 2),
                "status": "Submitted",
            }
        ).insert(ignore_permissions=True)
    return problems


def _settle_loyalty(doc, original: dict | None, points: int, rows: list[dict], gross: float) -> list[str]:
    """Spend, earn or give back points. Returns anything a manager should look at."""
    import frappe
    from nexus_pharmacy.api.loyalty_family import (
        record_loyalty_points_for_sale,
        redeem_loyalty_points_for_sale,
        reverse_loyalty_points_for_invoice,
    )

    if original:
        total = abs(float(original["grand_total"] or 0)) + abs(float(original["discount_amount"] or 0))
        reverse_loyalty_points_for_invoice(original["name"], doc.name, abs(gross) / total if total else 1.0)
        return []
    problems = []
    customer = str(doc.get("customer") or "")
    if points > 0:
        used = redeem_loyalty_points_for_sale(customer, doc.company, doc.name, points, gross)["points_redeemed"]
        if used < points:
            problems.append(f"The till gave a discount for {points} points, but {customer} only had {used:g}.")
    lines = [
        {
            "net_amount": float(i["qty"]) * float(i["rate"]),
            "category": "Pharmaceuticals" if frappe.db.get_value("Item", i["item_code"], "is_rx_only") else "OTC",
        }
        for i in rows
    ]
    record_loyalty_points_for_sale(customer, doc.company, doc.name, lines)
    return problems


def _known_sale(offline_id: str, company: str) -> str | None:
    import frappe

    found = frappe.db.get_value("POS Invoice", {"offline_client_id": offline_id}, ["name", "company"], as_dict=True)
    if found and found["company"] != company:
        frappe.throw(f"The receipt number {offline_id} is already in use.")
    return found["name"] if found else None


def sync_offline_sale(payload_json: str | dict) -> dict:
    """Idempotent endpoint ingesting offline POS sales & returns (POS-11, NFR-01, NFR-02)."""
    import frappe
    from erpnext.accounts.doctype.pos_invoice.pos_invoice import POSInvoice
    from frappe.utils import convert_utc_to_system_timezone, getdate, now_datetime

    frappe.only_for(list(TILL_CALLERS))
    payload = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
    offline_id: str = str(payload.get("offline_client_id") or "")
    if not offline_id or len(offline_id) > 140:
        frappe.throw("offline_client_id is required for idempotent sync.")
    company = assert_company_access(payload.get("company"))
    pos_profile = str(payload.get("pos_profile") or "")
    warehouse = assert_pos_profile(pos_profile, company)
    is_return = bool(int(payload.get("is_return") or 0))

    existing = _known_sale(offline_id, company)
    if existing:
        return {"status": "duplicate_ignored", "pos_invoice": existing}

    items: list[dict] = []
    points = 0
    try:
        items = [clean_sale_line(dict(line), is_return) for line in payload.get("items") or []]
        points = int(float(payload.get("loyalty_points_redeemed") or 0))
    except (TypeError, ValueError) as exc:
        frappe.throw(str(exc))
    if not items or len(items) > 500:
        frappe.throw("A sale needs between 1 and 500 lines.")
    if points < 0:
        frappe.throw("Invalid number of loyalty points.")

    # Check duplicate serial conflict with row lock (NFR-02)
    for line in items if not is_return else []:
        serial_no = line.get("gs1_serial_no")
        if serial_no:
            serial_status = frappe.db.get_value(
                "Serial No", serial_no, "track_and_trace_status", for_update=True
            )
            if serial_status == "Dispensed":
                known = frappe.db.get_value(
                    "POS Sync Exception", {"offline_client_id": offline_id, "exception_type": "Duplicate Serial Sold"}, "name"
                )
                if known:
                    return {"status": "conflict_logged", "exception": known}
                exc = frappe.get_doc(
                    {
                        "doctype": "POS Sync Exception",
                        "offline_client_id": offline_id,
                        "exception_type": "Duplicate Serial Sold",
                        "item_code": line.get("item_code"),
                        "serial_no": serial_no,
                        "payload_json": json.dumps(payload),
                        "status": "Open",
                    }
                )
                exc.insert(ignore_permissions=True)
                send_role_notification(
                    event_type="sync_conflict_alert",
                    subject=f"POS Sync Conflict: Duplicate Serial {serial_no}",
                    message=f"Offline sale {offline_id} sold already-dispensed serial {serial_no}. Review POS Sync Exception {exc.name}.",
                    reference_doctype="POS Sync Exception",
                    reference_name=exc.name or "",
                )
                return {"status": "conflict_logged", "exception": exc.name}

    made_at = normalize_sale_time(payload.get("created_at"))
    today = getdate() or date.today()
    sale_date = today
    if made_at:
        sale_date = min(today, convert_utc_to_system_timezone(datetime.strptime(made_at, "%Y-%m-%dT%H:%M:%SZ")).date())

    original = _original_sale(payload.get("return_against"), company, items) if is_return else None
    ensure_pos_opening_entry(company, pos_profile)
    price_list = frappe.db.get_value("POS Profile", pos_profile, "selling_price_list")

    cheap: list[str] = []
    old_price_items: set[str] = set()
    for row in items:
        code, rate = row["item_code"], row["rate"]
        if row.get("batch_no"):
            row["use_serial_batch_fields"] = 1
        row["warehouse"] = warehouse
        price, changed_lately = _list_price(code, str(price_list), today) if price_list and not is_return else (None, False)
        if price and rate < price * 0.99:
            cheap.append(f"{code}: sold at {rate:.2f}, list price {price:.2f}")
        if changed_lately:
            old_price_items.add(code)
        row["price_list_rate"] = float(price) if price else rate
        row["item_tax_template"] = frappe.db.get_value(
            "Item Tax", {"parent": code, "parenttype": "Item"}, "item_tax_template"
        )
        row["rate"] = rate * (1 - row["discount_percentage"] / 100)

    safe_payments = []
    for p in payload.get("payments") or []:
        amount = float(p.get("amount") or 0)
        if not math.isfinite(amount) or (amount > 0 if is_return else amount < 0):
            frappe.throw("Invalid payment amount.")
        if p.get("mode_of_payment"):
            safe_payments.append({"mode_of_payment": str(p["mode_of_payment"]), "amount": amount})
    paid = sum(p["amount"] for p in safe_payments)

    # Points are a discount on the whole receipt, so the tax receipt shows what was really paid.
    points_value = round(points * POINT_VALUE, 2)
    if original:
        try:
            points_value = refund_discount(
                abs(float(payload.get("loyalty_discount") or 0)), abs(paid), float(original["grand_total"] or 0), float(original["discount_amount"] or 0)
            )
        except ValueError as exc:
            frappe.throw(str(exc))

    # The connected till itself, whatever the sale says: the tax receipt chain is kept per device.
    pos_device = (till_device() or {}).get("name") or payload.get("pos_device")
    customer = resolve_till_customer(payload.get("customer"), payload.get("customer_phone"))
    if points and customer == "Walk-in Customer":
        frappe.throw("Points can only be used by a registered customer.")
    doc = cast(POSInvoice, frappe.get_doc(
        {
            "doctype": "POS Invoice",
            "offline_client_id": offline_id,
            "pos_profile": pos_profile,
            "pos_device": pos_device,
            "till_cashier": str(payload.get("cashier") or "")[:140],
            "branch_warehouse": warehouse,
            "customer": customer,
            "company": company,
            "is_return": int(is_return),
            "return_against": original["name"] if original else None,
            "return_reason": str(payload.get("return_reason") or "")[:140],
            "prescription": resolve_prescription(payload.get("prescription")),
            "approved_by_pin_user": payload.get("approved_by_pin_user"),
            "taxes_and_charges": frappe.db.get_value("POS Profile", pos_profile, "taxes_and_charges"),
            "apply_discount_on": "Grand Total",
            "discount_amount": -points_value if is_return else points_value,
            "items": items,
            "payments": safe_payments,
        }
    ))
    doc.flags.insurer = payload.get("insurance_company")
    doc.flags.sale_made_at = made_at
    doc.flags.till_sale = True
    doc.flags.sale_date = sale_date
    doc.flags.loyalty_discount = points_value
    doc.flags.old_price_items = old_price_items
    # ERPNext only copies the VAT rows in when the invoice is made on its own screen.
    doc.set_taxes()
    approved = {
        "type": "sale", "id": offline_id,
        "items": [[i.get(k) for k in ("item_code", "batch_no", "qty", "rate", "discount_percentage")] for i in payload.get("items", [])],
    }
    with till_approval(payload.get("approved_by_pin_user"), payload.get("approval"), approved, requester=payload.get("cashier")) as approval:
        try:
            doc.insert(ignore_permissions=True)
        except (frappe.UniqueValidationError, frappe.DuplicateEntryError):
            # The same sale arrived twice at once and the other request was first.
            frappe.db.rollback()
            existing = _known_sale(offline_id, company)
            if not existing:
                raise
            return {"status": "duplicate_ignored", "pos_invoice": existing}
        doc.submit()
    if abs(paid - float(doc.grand_total or 0)) > 0.05:
        frappe.throw(f"Till total {paid:.2f} does not match back-office total {doc.get('grand_total'):.2f} for {offline_id}.")
    flag_unproven(approval, offline_id, "POS Invoice", doc.name or "", payload)

    def review(kind: str, reasons: list[str]):
        if reasons:
            flag_for_review(kind, offline_id, "; ".join(reasons)[:1000], "POS Invoice", doc.name or "", payload)

    review("Sale Rule Broken", doc.flags.get("review") or [])
    gross = float(doc.grand_total or 0) + float(doc.discount_amount or 0)
    if not is_return:
        review("Price Below List", cheap)
        review("Insurance Split Differs", _record_insurance_claim(doc, payload))
    review("Loyalty Points Short", _settle_loyalty(doc, original, points, items, gross))

    # Update POS Device Registry last_sync_at
    if pos_device and frappe.db.exists("POS Device Registry", pos_device):
        frappe.db.set_value("POS Device Registry", pos_device, "last_sync_at", now_datetime())

    log_audit_event(
        action="offline_pos_sync",
        reference_doctype="POS Invoice",
        reference_name=doc.name or "",
        after_data={"offline_client_id": offline_id, "grand_total": doc.get("grand_total"), "cashier": payload.get("cashier")},
        device_id=pos_device or "",
    )
    return {
        "status": "synced",
        "pos_invoice": doc.name,
        "tax_authority_uuid": doc.get("tax_authority_uuid"),
        "tax_qr_payload": doc.get("tax_qr_payload"),
    }


def move_quarantine_stock(inv, target_warehouse: str, action: str, approver: str) -> str:
    """Move a return out of quarantine, to the shelf or out of stock. The caller checks who may do this."""
    import frappe

    stock_entry_type = "Material Transfer" if action == "release" else "Material Issue"
    inv_items = inv.get("items") or []
    se = frappe.get_doc(
        {
            "doctype": "Stock Entry",
            "stock_entry_type": stock_entry_type,
            "company": inv.get("company"),
            "adjustment_reason_code": "Quarantine Release" if action == "release" else "Quarantine Disposal",
            "approved_by_pin_user": approver,
            "items": [
                {
                    "item_code": row.item_code,
                    "qty": abs(row.qty),
                    "batch_no": row.batch_no,
                    "use_serial_batch_fields": 1 if row.batch_no else 0,
                    "s_warehouse": row.warehouse,
                    "t_warehouse": target_warehouse if action == "release" else None,
                }
                for row in inv_items
                if row.batch_no  # a delivery fee has no stock to move
            ],
        }
    )
    se.insert(ignore_permissions=True)
    se.submit()

    frappe.db.set_value("POS Invoice", inv.name, "quarantine_released_by", approver)
    log_audit_event(
        action=f"quarantine_{action}",
        reference_doctype="Stock Entry",
        reference_name=se.name or "",
        after_data={"pos_invoice": inv.name, "target_warehouse": target_warehouse, "approved_by": approver},
    )
    return se.name or ""


def should_give_up(attempts: int, age_hours: float, unreachable: bool) -> bool:
    """An outage is waited out for the 24 hours the tax authority allows; a refusal is tried ten times."""
    return age_hours >= 24 if unreachable else attempts >= 10


def send_compliance_message(name: str) -> bool:
    """Send one queued message. False when the service could not be reached, so the caller can stop trying more.

    The row stays locked meanwhile: the till and the scheduled job must never report the same receipt twice.
    """
    import frappe
    from frappe.utils import now_datetime

    kind_and_sale = frappe.db.get_value("Compliance Message Queue", name, ["message_type", "reference_name"], as_dict=True)
    waiting_sale = None
    if kind_and_sale and kind_and_sale["message_type"] == "ETA e-Receipt":
        waiting_sale = original_message(kind_and_sale["reference_name"])
        if waiting_sale and not send_compliance_message(waiting_sale):
            return False
        waiting_sale = original_message(kind_and_sale["reference_name"])

    msg = frappe.db.get_value(
        "Compliance Message Queue",
        name,
        ["name", "creation", "status", "company", "message_type", "reference_doctype", "reference_name", "payload_json", "attempts"],
        as_dict=True,
        for_update=True,
    )
    if not msg or msg["status"] not in ("Pending", "Retry"):
        frappe.db.commit()
        return True

    urls = frappe.db.get_value(
        "Company", msg["company"], ["eta_service_url", "saudi_service_url", "eu_service_url"], as_dict=True
    ) or {}
    endpoint, kind = resolve_compliance_endpoint(
        msg["message_type"],
        validate_service_url(str(urls.get("eta_service_url") or os.getenv("ETA_SERVICE_URL", "http://eta-service:8010"))),
        validate_service_url(str(urls.get("saudi_service_url") or os.getenv("SAUDI_SERVICE_URL", "http://saudi-service:8020"))),
        validate_service_url(str(urls.get("eu_service_url") or os.getenv("EU_SERVICE_URL", "http://eu-service:8040"))),
    )
    attempts = int(msg["attempts"] or 0) + 1
    unreachable = False
    problem = None  # why the tax service itself refused, when it says so
    try:
        payload = json.loads(msg["payload_json"])
        secrets = {}
        if kind == "eta":
            if waiting_sale:
                problem = {"code": "missing_details", "message": "The sale this return belongs to has not been accepted yet."}
                raise ValueError(problem["message"])
            payload = {**build_payload(msg["reference_name"], payload), "insurer": payload.get("insurer") or ""}
            secrets = {"device": device_details(msg["reference_name"])}
            frappe.db.set_value("Compliance Message Queue", name, "payload_json", json.dumps(payload, ensure_ascii=False))
        elif kind == "eta_b2b":  # tax numbers filled in since the invoice was made
            buyer = frappe.db.get_value("Sales Invoice", msg["reference_name"], "customer")
            payload["issuer_rin"] = payload.get("issuer_rin") or frappe.db.get_value("Company", msg["company"], "tax_id") or ""
            payload["receiver_rin"] = payload.get("receiver_rin") or frappe.db.get_value("Customer", buyer, "tax_id") or ""
        elif kind == "zatca":
            payload["seller_vat_no"] = frappe.db.get_value("Company", msg["company"], "tax_id") or ""
        elif kind == "rsd" and not payload.get("pharmacy_gln"):
            payload["pharmacy_gln"] = frappe.db.get_value("Company", msg["company"], "pharmacy_license_no") or ""
        resp = requests.post(endpoint, json={**payload, **secrets}, headers=service_headers(), timeout=60)
        # Pack reports to EDA are not open yet outside test mode: that must not hold back tax receipts.
        unreachable = resp.status_code >= 500 and kind != "eptts"
        if not resp.ok:
            try:
                detail = resp.json().get("detail")
            except ValueError:
                detail = None
            if isinstance(detail, dict) and detail.get("message"):
                # 409: already reported differently, or a pack that must not be supplied. Asking again changes nothing.
                problem = {"code": "rejected", **detail} if resp.status_code == 409 else detail
                raise ValueError(detail["message"])
            if resp.status_code == 422 and isinstance(detail, list):  # the message itself is wrong
                problem = {"code": "rejected"}
                raise ValueError("; ".join(f"{'.'.join(map(str, d.get('loc', [])[1:]))}: {d.get('msg')}" for d in detail if isinstance(d, dict)))
        resp.raise_for_status()
        body = resp.json()
        auth_uuid = body.get("uuid") or body.get("signature_value") or body.get("invoice_hash_b64") or body.get("invoice_hash") or body.get("event_id") or ""
        qr_payload = body.get("qr_url") or body.get("qr_code_payload") or body.get("qr_code_b64") or body.get("qr_tlv_base64") or ""
        frappe.db.set_value(
            "Compliance Message Queue",
            name,
            {
                "status": "Accepted",
                "authority_uuid": auth_uuid,
                "response_json": json.dumps(body, ensure_ascii=False),
                "attempts": attempts,
                "error_message": "Waiting for the electronic signature." if body.get("status") == "queued_for_signature" else "",
                "authority_status": {"accepted": "Checking", "accepted_sandbox": "Test only", "valid": "Valid"}.get(body.get("status"), "") if kind == "eta"
                else "Test only" if "sandbox" in f"{body.get('status')} {body.get('mode')}".lower() else "",
            },
        )
        if msg.get("reference_doctype") == "POS Invoice" and msg.get("reference_name") and kind in ("eta", "zatca", "tse"):
            frappe.db.set_value(
                "POS Invoice",
                msg["reference_name"],
                {"tax_authority_uuid": auth_uuid, "tax_qr_payload": qr_payload, "compliance_sync_status": "Accepted"},
            )
    except Exception as exc:
        unreachable = unreachable or isinstance(exc, (requests.ConnectionError, requests.Timeout))
        age_hours = (now_datetime() - msg["creation"]).total_seconds() / 3600
        code = (problem or {}).get("code")
        final = code in ("rejected", "too_late")  # the same receipt would only be refused again
        # Missing details are worth waiting for: they can be filled in any time during the 24 hours.
        give_up = final or should_give_up(attempts, age_hours, unreachable or code == "missing_details")
        already_told = code == "missing_details" and not give_up and frappe.db.exists(
            "Compliance Message Queue",
            {"company": msg["company"], "status": "Retry", "error_message": str(exc)[:500]},
        )
        frappe.db.set_value(
            "Compliance Message Queue",
            name,
            {"status": "Rejected" if code == "rejected" else "Failed" if give_up else "Retry", "error_message": str(exc)[:500], "attempts": attempts},
        )
        if give_up and kind in ("eta", "zatca") and msg.get("reference_name"):
            if msg.get("reference_doctype") == "POS Invoice":
                frappe.db.set_value("POS Invoice", msg["reference_name"], "compliance_sync_status", "Rejected" if code == "rejected" else "Failed")
            from nexus_pharmacy.api.alerts import _later

            _later("alert_owners", company=msg["company"], text=f"Tax receipt {msg['reference_name']} was not accepted.")
        if give_up or (code == "missing_details" and not already_told):
            waiting = "" if give_up else " It is sent by itself once this is filled in, within 24 hours of the sale."
            send_role_notification(
                event_type="eta_submission_failed",
                subject=f"Tax receipt {'not sent' if give_up else 'waiting for details'} ({msg['message_type']}): {msg.get('reference_name')}",
                message=f"{str(exc)[:1000]}{waiting}",
                reference_doctype="Compliance Message Queue",
                reference_name=name,
                company=msg["company"],
            )
    frappe.db.commit()
    return not unreachable


def dispatch_pending_compliance_messages():
    """Cron job pushing queued compliance messages oldest-first to regional microservices (Egypt/Saudi/EU).

    Every waiting message gets its turn, so ones that wait for missing details don't hold newer ones past the 24 hours.
    """
    import frappe

    stop_at = time.monotonic() + DISPATCH_SECONDS
    failures: dict[str, int] = {}
    for msg in frappe.get_all(
        "Compliance Message Queue",
        filters={"status": ["in", ["Pending", "Retry"]]},
        fields=["name", "message_type"],
        order_by="creation asc",
        limit=2000,
    ):
        kind = msg["message_type"]
        if failures.get(kind, 0) >= 3:
            continue  # that service is down: leave the rest for the next run
        if time.monotonic() > stop_at:
            break
        failures[kind] = 0 if send_compliance_message(msg["name"]) else failures.get(kind, 0) + 1


def get_receipt_details(pos_profile: str, sale_ids: str | list | None = None) -> dict:
    """The pharmacy's details for printed receipts, and the tax number and QR of these till sales (POS-10).

    Sales still waiting are reported to the tax authority now, so the customer's receipt can carry the number.
    """
    import frappe

    frappe.only_for(list(TILL_CALLERS))
    # get_value() returns None when nothing matches; `or {}` keeps the lookups below safe
    assert_pos_profile(pos_profile)
    profile = frappe.db.get_value("POS Profile", pos_profile, ["company", "warehouse"], as_dict=True) or {}
    ids = (json.loads(sale_ids) if isinstance(sale_ids, str) else sale_ids or [])[:20]
    invoices = frappe.get_all(
        "POS Invoice", {"offline_client_id": ["in", ids or [""]], "company": profile.get("company"), "docstatus": 1}, pluck="name"
    )
    for name in frappe.get_all(
        "Compliance Message Queue",
        {"reference_doctype": "POS Invoice", "reference_name": ["in", invoices or [""]], "status": ["in", ["Pending", "Retry"]]},
        order_by="creation asc",
        pluck="name",
    ):
        if not send_compliance_message(name):
            break

    company = frappe.db.get_value(
        "Company",
        profile.get("company"),
        ["company_name", "trade_name_ar", "tax_id", "phone_no", "pharmacy_license_no", "receipt_footer", "country_pack", "default_currency",
         "prescription_valid_days", "arabic_digits"],
        as_dict=True,
    ) or {}
    branch = frappe.db.get_value(
        "Warehouse", profile.get("warehouse"), ["building_number", "address_line_1", "address_line_2", "city", "phone_no", "mobile_no", "branch_license_no"], as_dict=True
    ) or {}
    return {
        "pharmacy": {
            "name_en": company.get("company_name") or "",
            "name_ar": company.get("trade_name_ar") or "",
            "tax_no": company.get("tax_id") or "",
            "license_no": branch.get("branch_license_no") or company.get("pharmacy_license_no") or "",
            "address": ", ".join(p for p in (" ".join(x for x in (branch.get("building_number"), branch.get("address_line_1")) if x), branch.get("address_line_2"), branch.get("city")) if p),
            "phone": branch.get("phone_no") or branch.get("mobile_no") or company.get("phone_no") or "",
            "footer": company.get("receipt_footer") or "",
            "country_pack": company.get("country_pack") or "Egypt",
            "currency": company.get("default_currency") or "EGP",
            "warehouse": profile.get("warehouse") or "",
            "rx_valid_days": int(company.get("prescription_valid_days") or 0) or DEFAULT_RX_VALID_DAYS,
            "arabic_digits": bool(company.get("arabic_digits")),
        },
        "tax": [
            dict(r)
            for r in frappe.get_all(
                "POS Invoice",
                {"name": ["in", invoices or [""]], "tax_authority_uuid": ["is", "set"]},
                ["offline_client_id as id", "tax_authority_uuid as uuid", "tax_qr_payload as qr"],
            )
        ],
    }


def void_pos_invoice(invoice_name: str, approver_user: str, pin: str, reason: str = "") -> dict:
    """Void a paid POS Invoice with second-user PIN verification if not yet accepted by tax authority (ROLE-02)."""
    import frappe
    from nexus_pharmacy.api.security import verify_second_user_pin

    if not str(reason or "").strip():
        frappe.throw("A reason is required to void a sale after payment.")

    requested_by = require_role(STAFF_ROLES)
    doc = frappe.get_doc("POS Invoice", invoice_name, for_update=True)
    assert_company_access(str(doc.get("company") or ""))
    if doc.docstatus != 1:
        frappe.throw(f"POS Invoice {invoice_name} is not submitted.")
    if doc.get("compliance_sync_status") == "Accepted" or doc.get("tax_authority_uuid"):
        frappe.throw("Cannot void an invoice already accepted by the tax authority. Create a Return / Credit Note instead.")
    verify_second_user_pin(approver_user=approver_user, pin=pin, action="void_after_payment")

    frappe.db.set_value(
        "POS Invoice",
        invoice_name,
        {"approved_by_pin_user": approver_user, "return_reason": str(reason).strip()[:140]},
    )
    doc.reload()
    doc.flags.ignore_permissions = True  # who may do this was checked above
    doc.cancel()
    return {"status": "voided", "pos_invoice": invoice_name, "approved_by": approver_user, "requested_by": requested_by}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        sync_offline_sale = frappe.whitelist(methods=["POST"])(sync_offline_sale)
        sync_shift_close = frappe.whitelist(methods=["POST"])(sync_shift_close)
        get_receipt_details = frappe.whitelist(methods=["POST"])(get_receipt_details)
        void_pos_invoice = frappe.whitelist(methods=["POST"])(void_pos_invoice)
except ImportError:
    pass
