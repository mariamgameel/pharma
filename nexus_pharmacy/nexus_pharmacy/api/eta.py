"""What the Egyptian tax service needs to know about a till sale, and following up on its answers (CMP-EG-01)."""

from __future__ import annotations

import json
import os

import requests
from nexus_pharmacy.api.notifications import send_role_notification

# ERPNext unit -> ETA unit code. Anything else counts as "each".
UNIT_CODES = {"box": "BOX", "pack": "PK", "bottle": "BO"}


def split_price(qty: float, list_price: float, rate: float, net_amount: float, vat_rate: float, vat_included: bool) -> dict:
    """Line value before and after discount, both without VAT and without a sign (returns are positive too)."""
    gross = abs(qty) * (list_price or rate)
    if vat_included:
        gross /= 1 + vat_rate / 100
    net = abs(net_amount)
    return {"gross": round(max(gross, net), 5), "net": round(net, 5)}


def payment_code(payments: list[dict]) -> str:
    """ETA allows one payment method per receipt: the largest the customer paid with, and whether an insurer joined in."""
    own = [p for p in payments if p["mode"] != "Insurance Share" and p["amount"]]
    insured = any(p["mode"] == "Insurance Share" and p["amount"] for p in payments)
    if not own:
        return "CC" if insured else "O"
    main = max(own, key=lambda p: abs(p["amount"]))
    if main["type"] == "Cash":
        return "CC" if insured else "C"
    if any(word in main["mode"].lower() for word in ("card", "visa", "master")):
        return "VC" if insured else "V"
    return "O"


def build_payload(invoice: str, sent_with_sale: dict) -> dict:
    """Read fresh from the back office each time, so filling in a missing detail also repairs waiting receipts."""
    import frappe

    doc = frappe.get_doc("POS Invoice", invoice)
    company = frappe.db.get_value("Company", doc.company, ["tax_id", "company_name", "trade_name_ar", "eta_activity_code"], as_dict=True)
    warehouse = frappe.db.get_value("POS Device Registry", doc.pos_device, "branch_warehouse") if doc.pos_device else None
    branch = frappe.db.get_value(
        "Warehouse",
        warehouse or frappe.db.get_value("POS Profile", doc.pos_profile, "warehouse"),
        ["eta_branch_code", "state", "city", "address_line_1", "building_number", "pin"],
        as_dict=True,
    ) or frappe._dict()

    vat_rates: dict[str, float] = {}
    for tax in doc.taxes:
        for item, (rate, _amount) in json.loads(tax.item_wise_tax_detail or "{}").items():
            vat_rates[item] = vat_rates.get(item, 0) + float(rate or 0)
    vat_included = any(t.included_in_print_rate for t in doc.taxes)

    items = []
    for row in doc.items:
        item = frappe.get_cached_doc("Item", row.item_code)
        rate = vat_rates.get(row.item_code) or vat_rates.get(row.item_name) or 0.0
        items.append(
            {
                "item_code": row.item_code,
                "tax_code": (item.egs_gs1_item_code or "").strip(),
                "description": item.brand_name_ar or item.item_name,
                "unit": UNIT_CODES.get((row.uom or "").lower(), "EA"),
                "qty": abs(float(row.qty)),
                "vat_rate": rate,
                "vat_free_reason": (item.vat_free_reason or "")[:4],
                **split_price(float(row.qty), float(row.price_list_rate or 0), float(row.rate), float(row.net_amount), rate, vat_included),
            }
        )

    payments = [{"mode": p.mode_of_payment, "type": p.type, "amount": float(p.amount or 0)} for p in doc.payments]
    original = {}
    if doc.is_return and doc.return_against:
        original = frappe.db.get_value(
            "POS Invoice", doc.return_against, ["tax_authority_uuid", "creation"], as_dict=True
        ) or {}
        first = frappe.db.get_value(
            "Compliance Message Queue", {"reference_name": doc.return_against, "message_type": "ETA e-Receipt"}, "payload_json"
        )
        original["issued_at"] = json.loads(first or "{}").get("issued_at")
        if original.get("creation") and not original["issued_at"]:
            from frappe.utils import convert_timezone_to_utc

            original["issued_at"] = convert_timezone_to_utc(original["creation"]).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "tenant_id": doc.company,
        "receipt_number": doc.name,
        "issued_at": sent_with_sale["issued_at"],
        "currency": doc.currency or "EGP",
        "is_return": bool(doc.is_return),
        "original_uuid": original.get("tax_authority_uuid") or "",
        "original_issued_at": original.get("issued_at") or "",
        "total_amount": abs(float(doc.grand_total)),
        "payment_method": payment_code(payments),
        "insurer": sent_with_sale.get("insurer") or "",
        "insurer_share": abs(sum(p["amount"] for p in payments if p["mode"] == "Insurance Share")),
        "buyer_name": doc.customer_name if doc.customer_name != "Walk-in Customer" else "",
        "buyer_national_id": frappe.db.get_value("Customer", doc.customer, "national_id_optional") or "",
        "seller": {
            "rin": "".join(c for c in company.tax_id or "" if c.isdigit()),
            "name": company.trade_name_ar or company.company_name,
            "activity_code": company.eta_activity_code or "",
            "branch_code": branch.eta_branch_code or "",
            "governorate": branch.state or "",
            "city": branch.city or "",
            "street": branch.address_line_1 or "",
            "building": branch.building_number or "",
            "postal_code": branch.pin or "",
        },
        "items": items,
    }


def device_details(invoice: str) -> dict:
    """The till's ETA registration. Holds secrets: added to the request only, never saved with the message."""
    import frappe

    code = frappe.db.get_value("POS Invoice", invoice, "pos_device")
    if not code:
        return {}
    device = frappe.get_doc("POS Device Registry", code)
    return {
        "code": code,
        "serial": device.eta_pos_serial or "",
        "os_version": device.eta_os_version or "Windows 11",
        "client_id": device.eta_client_id or "",
        "client_secret": device.get_password("eta_client_secret", raise_exception=False) or "",
        "preshared_key": device.get_password("eta_preshared_key", raise_exception=False) or "",
    }


def original_message(invoice: str) -> str | None:
    """For a return: the sale's own message when it is still waiting. ETA must know the sale first."""
    import frappe

    against = frappe.db.get_value("POS Invoice", invoice, "return_against")
    return against and frappe.db.get_value(
        "Compliance Message Queue",
        {"reference_name": against, "message_type": "ETA e-Receipt", "status": ["!=", "Accepted"]},
        "name",
    )


def service_post(company: str, path: str, body: dict) -> requests.Response:
    import frappe

    from nexus_pharmacy.api.security import service_headers, validate_service_url

    # The request holds the till's ETA secrets, so it must only ever go to our own service.
    url = validate_service_url(
        str(frappe.db.get_value("Company", company, "eta_service_url") or os.getenv("ETA_SERVICE_URL", "http://eta-service:8010"))
    )
    return requests.post(f"{url}{path}", json=body, headers=service_headers(), timeout=30)


def check_submitted_receipts():
    """Every few minutes: ETA takes receipts in first and validates them afterwards. Tell the pharmacy about refusals."""
    import frappe

    for msg in frappe.get_all(
        "Compliance Message Queue",
        {"message_type": "ETA e-Receipt", "status": "Accepted", "authority_status": "Checking"},
        ["name", "company", "reference_name"],
        order_by="modified asc",
        limit=50,
    ):
        try:
            resp = service_post(
                msg.company,
                "/api/v1/eta/receipts/check",
                {"tenant_id": msg.company, "receipt_number": msg.reference_name, "device": device_details(msg.reference_name)},
            )
            resp.raise_for_status()
        except requests.RequestException:
            return  # the service or ETA is down; the next run tries again
        answer = resp.json()
        if answer["result"] == "valid":
            frappe.db.set_value("Compliance Message Queue", msg.name, "authority_status", "Valid")
        elif answer["result"] == "invalid":
            frappe.db.set_value(
                "Compliance Message Queue",
                msg.name,
                {"authority_status": "Invalid", "status": "Rejected", "error_message": answer["errors"][:500]},
            )
            frappe.db.set_value("POS Invoice", msg.reference_name, "compliance_sync_status", "Rejected")
            send_role_notification(
                event_type="eta_submission_failed",
                subject=f"ETA found a mistake in receipt {msg.reference_name}",
                message=f"{answer['errors']} Correct it, then open the message and choose Send Again.",
                reference_doctype="Compliance Message Queue",
                reference_name=msg.name,
            )
        else:
            frappe.db.set_value("Compliance Message Queue", msg.name, "authority_status", "Checking")  # to the back of the line
        frappe.db.commit()


def send_again(name: str) -> dict:
    """Button on the message: try once more after correcting what was wrong."""
    import frappe
    from nexus_pharmacy.api.pos import send_compliance_message

    from nexus_pharmacy.api.security import ACCOUNTING_ROLES, PHARMACIST_ROLES, assert_company_access, require_role

    require_role(ACCOUNTING_ROLES + PHARMACIST_ROLES)
    doc = frappe.get_doc("Compliance Message Queue", name, for_update=True)
    assert_company_access(str(doc.get("company") or ""))
    if doc.status in ("Accepted", "Cancelled"):
        frappe.throw(f"This message can't be sent again: it is {doc.status}.")
    frappe.db.set_value("Compliance Message Queue", name, {"status": "Pending", "attempts": 0})
    send_compliance_message(name)
    return frappe.db.get_value("Compliance Message Queue", name, ["status", "error_message"], as_dict=True)


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        send_again = frappe.whitelist(methods=["POST"])(send_again)
except ImportError:
    pass
