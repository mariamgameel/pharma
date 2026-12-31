"""White-Label Customer Web Ordering Storefront & Self-Service Portal APIs (APP-01, APP-02, APP-03, DEL-01/02)."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time
from typing import Any

from nexus_pharmacy.api.security import _signing_key, as_bool, too_many

PORTAL_OTP_TTL_SECONDS = 300
PORTAL_TOKEN_TTL_SECONDS = 900
MAX_PORTAL_OTP_ATTEMPTS = 5
PORTAL_OTP_LOCK_SECONDS = 900
MAX_ORDER_LINES = 50
DEFAULT_DELIVERY_FEE = 25.0


def _issue_portal_token(phone: str, ttl_seconds: int = PORTAL_TOKEN_TTL_SECONDS) -> str:
    exp = int(time.time()) + ttl_seconds
    nonce = secrets.token_hex(8)
    payload = f"portal|{phone}|{exp}|{nonce}"
    sig = hmac.new(_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}|{sig}"


def verify_portal_token(token: str | None, expected_phone: str, now_ts: int | None = None) -> bool:
    if not token or not expected_phone:
        return False
    parts = token.split("|")
    if len(parts) != 5 or parts[0] != "portal":
        return False
    _, phone, exp_str, nonce, provided_sig = parts
    if phone != expected_phone:
        return False
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    current = int(time.time()) if now_ts is None else now_ts
    if current > exp:
        return False
    payload = f"portal|{phone}|{exp_str}|{nonce}"
    expected_sig = hmac.new(_signing_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_sig, provided_sig)


def _assert_portal_token(phone: str, portal_token: str | None) -> None:
    import frappe

    if not verify_portal_token(portal_token, phone):
        frappe.throw("Invalid or expired customer portal verification token. Please verify your phone with OTP.", frappe.AuthenticationError)


def clean_shop_phone(phone: str | None) -> str:
    """The phone as typed, without spaces or dashes; raises ValueError when it can't be a phone number."""
    compact = re.sub(r"[\s\-()]", "", str(phone or ""))
    if not re.fullmatch(r"\+?[0-9]{8,15}", compact):
        raise ValueError("Enter a valid phone number.")
    return compact


def _phone(phone: str | None) -> str:
    import frappe

    try:
        return clean_shop_phone(phone)
    except ValueError as exc:
        frappe.throw(str(exc))
        return ""


def _limit(what: str, limit: int, seconds: int, *keys: str) -> None:
    """Anyone on the internet can call this page, so each address (and phone) gets only so many tries."""
    import frappe

    address = str(getattr(frappe.local, "request_ip", "") or "unknown")
    hits = [too_many(f"shop:{what}:{k}", limit, seconds) for k in keys] + [too_many(f"shop:{what}:ip:{address}", limit * 5, seconds)]
    if any(hits):
        frappe.throw("Too many tries. Please wait a while and try again.", getattr(frappe, "RateLimitExceededError", None))


def _shop_company(company: str | None) -> str:
    import frappe

    # SHOP_COMPANY in .env says whose shop this is when the site holds more than one company.
    name = str(os.getenv("SHOP_COMPANY", "").strip() or company or frappe.defaults.get_global_default("company") or "")
    if not name or not frappe.db.exists("Company", name):
        frappe.throw("This shop was not found.")
    return name


def new_shop_customer(name: str, phone: str) -> str:
    """A new customer record. Never matched by name: the name was typed by a stranger."""
    import frappe

    doc = frappe.get_doc(
        {
            "doctype": "Customer", "customer_name": name[:140], "customer_type": "Individual", "mobile_no": phone,
            "customer_group": "Individual" if frappe.db.exists("Customer Group", "Individual") else None, "territory": "All Territories",
        }
    )
    doc.insert(ignore_permissions=True)
    return str(doc.name)


def request_portal_otp(phone: str) -> dict[str, Any]:
    """Generate and send a 6-digit OTP for customer portal authentication (APP-03)."""
    import frappe
    from nexus_pharmacy.api.messaging import WhatsAppCloudClient

    clean_phone = _phone(phone)
    _limit("otp", 3, 900, clean_phone)
    otp = f"{secrets.randbelow(1_000_000):06d}"
    otp_digest = hmac.new(_signing_key(), f"otp|{clean_phone}|{otp}".encode("utf-8"), hashlib.sha256).hexdigest()
    res = WhatsAppCloudClient().send_text(clean_phone, f"Your pharmacy portal verification code is: {otp} (valid for 5 minutes).")
    if res["status"] != "sent":
        frappe.throw("The code can't be sent right now. Please call the pharmacy.")
    # The number of wrong tries is kept: asking for a new code must not give new tries.
    frappe.cache().set_value(f"portal_otp:{clean_phone}", otp_digest, expires_in_sec=PORTAL_OTP_TTL_SECONDS)
    return {"sent": True, "expires_in": PORTAL_OTP_TTL_SECONDS}


def verify_portal_otp(phone: str, otp: str) -> dict[str, Any]:
    """Verify a 6-digit customer portal OTP and issue a short-lived signed portal_token."""
    import frappe

    clean_phone = _phone(phone)
    clean_otp = str(otp or "").strip()
    cache = frappe.cache()
    _limit("otp_try", MAX_PORTAL_OTP_ATTEMPTS, PORTAL_OTP_LOCK_SECONDS, clean_phone)

    stored_digest = cache.get_value(f"portal_otp:{clean_phone}")
    if not stored_digest:
        frappe.throw("Verification code expired or not requested.")
    provided_digest = hmac.new(_signing_key(), f"otp|{clean_phone}|{clean_otp}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(str(stored_digest), provided_digest):
        frappe.throw("Invalid verification code.")

    cache.delete_value(f"portal_otp:{clean_phone}")
    token = _issue_portal_token(clean_phone)
    return {"verified": True, "portal_token": token, "expires_in": PORTAL_TOKEN_TTL_SECONDS}


def validate_storefront_order_payload(payload: dict[str, Any]) -> tuple[bool, str | None]:
    """Validate customer web order input before creating a Delivery Order (APP-02, DEL-02)."""
    phone = str(payload.get("phone") or "").strip()
    if not phone:
        return False, "Customer phone number is required."
    items = payload.get("items") or []
    has_rx = bool(payload.get("rx_scan_data_url") or payload.get("has_rx_upload"))
    if not items and not has_rx:
        return False, "Add at least one OTC item or upload a prescription photo."
    fulfillment = str(payload.get("fulfillment_mode") or "delivery").lower()
    if fulfillment == "delivery" and not str(payload.get("address") or "").strip():
        return False, "Delivery address is required for home delivery orders."
    return True, None


def _shop_price(item: dict[str, Any]) -> float:
    """The price of a whole pack, the only thing the shop sells."""
    import frappe

    price = float(item.get("regulated_public_price") or item.get("standard_rate") or 0)
    if price <= 0:
        price = float(frappe.db.get_value("Item Price", {"item_code": item["name"], "selling": 1}, "price_list_rate") or 0)
    return round(price, 2)


def get_storefront_catalog(company: str, search: str | None = None, limit: int = 60) -> list[dict[str, Any]]:
    """Return public OTC & cosmetics catalog for customer web ordering (excludes Rx-only & controlled drugs)."""
    import frappe

    _limit("catalog", 60, 60)
    _shop_company(company)
    q = (search or "").strip()[:60]
    like = f"%{q}%"
    filters: dict[str, Any] = {
        "disabled": 0,
        "is_sales_item": 1,
        "is_rx_only": 0,
        "controlled_drug_schedule": ["in", ["None", ""]],
    }
    rows = frappe.get_all(
        "Item",
        filters=filters,
        or_filters=[[f, "like", like] for f in ("name", "brand_name_en", "brand_name_ar", "generic_scientific_name")] if q else None,
        fields=[
            "name",
            "brand_name_ar",
            "brand_name_en",
            "generic_scientific_name",
            "dosage_form",
            "regulated_public_price",
            "standard_rate",
            "item_group",
        ],
        limit=min(200, max(1, int(limit))),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        name_en = str(r.get("brand_name_en") or r["name"])
        name_ar = str(r.get("brand_name_ar") or name_en)
        generic = str(r.get("generic_scientific_name") or "")
        price = _shop_price(r)
        if price <= 0:
            continue
        out.append(
            {
                "item_code": r["name"],
                "brand_name_ar": name_ar,
                "brand_name_en": name_en,
                "generic_name": generic,
                "dosage_form": str(r.get("dosage_form") or ""),
                "category": str(r.get("item_group") or "OTC"),
                "price": round(price, 2),
            }
        )
    return out


def _order_lines(items: list) -> tuple[list[dict[str, Any]], float, bool]:
    """Lines at our own prices. Whatever price the browser sent is ignored. Returns the lines, their total, and if any needs a pharmacist."""
    import frappe

    if len(items) > MAX_ORDER_LINES:
        frappe.throw(f"An order can have up to {MAX_ORDER_LINES} products.")
    lines, total, needs_rx = [], 0.0, False
    for i in items:
        item_code = str(i.get("item_code") or "").strip()
        qty = float(i.get("qty") or 0)
        if not item_code or not math.isfinite(qty) or not 0 < qty <= 100:
            frappe.throw("One of the products has an invalid quantity.")
        meta = frappe.db.get_value(
            "Item",
            item_code,
            ["name", "disabled", "is_sales_item", "is_rx_only", "controlled_drug_schedule", "regulated_public_price", "standard_rate"],
            as_dict=True,
        )
        if not meta or meta["disabled"] or not meta["is_sales_item"]:
            frappe.throw("One of the products is not sold here.")
        if (meta["controlled_drug_schedule"] or "None") != "None":
            frappe.throw("Controlled medicines can only be bought in the pharmacy.")
        rate = _shop_price(meta)
        if rate <= 0:
            frappe.throw("One of the products has no price. Please call the pharmacy.")
        needs_rx = needs_rx or bool(meta["is_rx_only"])
        lines.append({"item_code": item_code, "qty": qty, "rate": rate})
        total += qty * rate
    return lines, round(total, 2), needs_rx


def _delivery_details(company: str, zone_name: str, wanted_branch: str, items_total: float) -> tuple[float, str | None]:
    """Fee and branch from our own records. A branch or zone of another company is refused."""
    import frappe

    branch = wanted_branch or None
    fee = None
    if zone_name:
        zone = frappe.db.get_value(
            "Delivery Zone", {"name": zone_name, "company": company, "active": 1},
            ["delivery_fee", "branch_warehouse", "free_delivery_threshold"], as_dict=True,
        )
        if not zone:
            frappe.throw("We don't deliver to this area.")
        branch = zone["branch_warehouse"]
        free_above = float(zone["free_delivery_threshold"] or 0)
        fee = 0.0 if free_above > 0 and items_total >= free_above else max(0.0, float(zone["delivery_fee"] or 0))
    if branch and frappe.db.get_value("Warehouse", {"name": branch, "company": company, "is_group": 0, "disabled": 0}, "name") is None:
        frappe.throw("This branch was not found.")
    if fee is None:
        fee = float(frappe.db.get_value("Warehouse", branch, "delivery_fee") or 0) if branch else 0.0
        fee = fee if fee > 0 else DEFAULT_DELIVERY_FEE
    return fee, branch


def submit_storefront_order(payload_json: str | dict) -> dict[str, Any]:
    """Create a Delivery Order from the white-label web storefront with Rx review & online payment support (APP-02)."""
    import frappe
    from nexus_pharmacy.api.payment_gateways import create_online_payment_intent, gateway_for
    from nexus_pharmacy.api.prescriptions import decode_scan

    payload = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
    ok, err = validate_storefront_order_payload(payload)
    if not ok:
        frappe.throw(err or "Invalid storefront order.")

    phone = _phone(payload.get("phone"))
    _limit("order", 5, 3600, phone)
    company = _shop_company(payload.get("company"))
    rx_scan = str(payload.get("rx_scan_data_url") or "").strip()
    raw_bytes, ext = b"", ""
    try:
        if rx_scan:
            raw_bytes, ext = decode_scan(rx_scan)
    except ValueError as exc:
        frappe.throw(str(exc))

    verified_items, items_total, needs_rx = _order_lines(payload.get("items") or [])
    has_rx = needs_rx or bool(rx_scan or as_bool(payload.get("has_rx_upload")))
    fulfillment = "pickup" if str(payload.get("fulfillment_mode") or "delivery").lower() == "pickup" else "delivery"
    payment_mode = "online" if str(payload.get("payment_mode") or "cod").lower() == "online" else "cod"
    delivery_fee, branch_warehouse = _delivery_details(
        company, str(payload.get("delivery_zone") or "").strip() if fulfillment == "delivery" else "",
        str(payload.get("branch_warehouse") or "").strip(), items_total,
    )
    if fulfillment == "pickup":
        delivery_fee = 0.0
    grand_total = round(items_total + delivery_fee, 2)
    customer_name = str(payload.get("customer_name") or phone).strip()[:140]
    known = frappe.db.get_value("Customer", {"mobile_no": phone}, "name")
    note = str(payload.get("note") or "")[:500]

    order_doc = frappe.get_doc(
        {
            "doctype": "Delivery Order",
            "company": company,
            "channel": "Web Widget",
            "customer": str(known) if known else new_shop_customer(customer_name, phone),
            "contact_phone": phone,
            "delivery_address": str(payload.get("address") or "")[:500] if fulfillment == "delivery" else "Branch Pickup",
            "branch_warehouse": branch_warehouse,
            "delivery_fee": delivery_fee,
            # Collected at the door unless the payment company tells us it was paid (payment_webhook)
            "cod_amount": grand_total,
            "has_rx_items": 1 if has_rx else 0,
            "status": "Rx Review" if has_rx else "New",
            "customer_note": f"Fulfillment: {fulfillment} | Payment: {payment_mode}" + (f" | {note}" if note else ""),
            "items": verified_items,
        }
    )
    order_doc.insert(ignore_permissions=True)

    # Save uploaded Rx photo/PDF scan to File & attach to Delivery Order
    if rx_scan:
        file_doc = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": f"rx-{order_doc.name}.{ext}",
                "attached_to_doctype": "Delivery Order",
                "attached_to_name": order_doc.name,
                "content": raw_bytes,
                "is_private": 1,
            }
        )
        file_doc.save(ignore_permissions=True)
        order_doc.db_set("prescription_attachment", file_doc.get("file_url"), update_modified=False)

    payment_intent = None
    if payment_mode == "online" and grand_total > 0:
        country_pack = str(frappe.db.get_value("Company", company, "country_pack") or "Egypt")
        gateway = gateway_for(country_pack)
        currency = "SAR" if country_pack == "Saudi Arabia" else "EUR" if country_pack == "Germany" else "EGP"
        payment_intent = create_online_payment_intent(gateway, grand_total, currency, order_doc.name or "WEB", phone, customer_name)
        if payment_intent["status"] == "created":
            order_doc.db_set("payment_reference", f"{gateway}:open:{payment_intent['intent_id']}"[:140], update_modified=False)

    return {
        "order_id": order_doc.name,
        "status": order_doc.get("status"),
        "requires_rx_review": has_rx,
        "grand_total": grand_total,
        "payment_intent": payment_intent,
    }


def get_customer_portal_summary(phone: str, company: str | None = None, portal_token: str | None = None) -> dict[str, Any]:
    """Self-service customer portal: orders, loyalty balance, refill dates, and consent flags (APP-03)."""
    import frappe
    from nexus_pharmacy.api.loyalty_family import _get_customer_loyalty_balance_internal

    clean_phone = _phone(phone)
    _assert_portal_token(clean_phone, portal_token)

    cust = frappe.db.get_value(
        "Customer",
        {"mobile_no": clean_phone},
        [
            "name",
            "customer_name",
            "consent_transactional",
            "consent_refill_reminders",
            "consent_marketing",
            "consent_ai_health_segments",
        ],
        as_dict=True,
    )
    if not cust:
        return {"found": False}

    orders = frappe.get_all(
        "Delivery Order",
        filters={"contact_phone": clean_phone, "customer": cust["name"]},
        fields=["name", "status", "channel", "cod_amount", "creation", "has_rx_items"],
        order_by="creation desc",
        limit=20,
    )
    loyalty = _get_customer_loyalty_balance_internal(clean_phone, company=_shop_company(company))
    refills = frappe.get_all(
        "Customer Chronic Profile",
        filters={"customer": cust["name"], "reminder_enabled": 1},
        fields=["item_code", "next_refill_date", "refill_interval_days"],
    )
    return {
        "found": True,
        "customer_name": cust.get("customer_name") or cust["name"],
        "loyalty_points": loyalty.get("loyalty_points", 0.0),
        "cashback_value": loyalty.get("cashback_value", 0.0),
        "orders": orders,
        "refills": refills,
        "consents": {
            "transactional": bool(cust.get("consent_transactional")),
            "refill_reminders": bool(cust.get("consent_refill_reminders")),
            "marketing": bool(cust.get("consent_marketing")),
            "ai_health_segments": bool(cust.get("consent_ai_health_segments")),
        },
    }


def update_customer_portal_consents(
    phone: str, consents_json: str | dict, language: str = "ar", portal_token: str | None = None
) -> dict[str, Any]:
    """Allow customers to update their granular privacy consents directly from the web storefront (APP-03, DP-01)."""
    import frappe
    from nexus_pharmacy.api.privacy import CONSENT_PURPOSES, _record_customer_consent_internal

    clean_phone = _phone(phone)
    _assert_portal_token(clean_phone, portal_token)
    cust = frappe.db.get_value("Customer", {"mobile_no": clean_phone}, "name")
    if not cust:
        frappe.throw("Customer not found for this phone number.")
    consents = json.loads(consents_json) if isinstance(consents_json, str) else consents_json
    updated = []
    for purpose, granted in (consents or {}).items():
        if purpose in CONSENT_PURPOSES:
            _record_customer_consent_internal(
                customer=str(cust),
                purpose=purpose,
                granted=as_bool(granted),
                channel="Web",
                wording_version="web-portal-v1",
                language=language,
            )
            updated.append(purpose)
    return {"updated": updated}


def request_customer_self_export(phone: str, portal_token: str | None = None) -> dict[str, Any]:
    """Self-service DSAR data export for a customer via the web storefront (APP-03, DP-05)."""
    import frappe

    clean_phone = _phone(phone)
    _assert_portal_token(clean_phone, portal_token)
    cust = frappe.db.get_value(
        "Customer",
        {"mobile_no": clean_phone},
        [
            "name",
            "customer_name",
            "mobile_no",
            "consent_transactional",
            "consent_refill_reminders",
            "consent_marketing",
            "consent_ai_health_segments",
        ],
        as_dict=True,
    )
    if not cust:
        return {"found": False}
    orders = frappe.get_all(
        "Delivery Order",
        filters={"contact_phone": clean_phone, "customer": cust["name"]},
        fields=["name", "status", "channel", "cod_amount", "creation"],
        limit=50,
    )
    consents = frappe.get_all(
        "Customer Consent",
        filters={"customer": cust["name"]},
        fields=["purpose", "status", "channel", "wording_version", "recorded_at"],
        limit=50,
    )
    return {
        "found": True,
        "customer": cust,
        "orders": orders,
        "consents": consents,
    }


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_storefront_catalog = frappe.whitelist(allow_guest=True, methods=["POST"])(get_storefront_catalog)
        submit_storefront_order = frappe.whitelist(allow_guest=True, methods=["POST"])(submit_storefront_order)
        request_portal_otp = frappe.whitelist(allow_guest=True, methods=["POST"])(request_portal_otp)
        verify_portal_otp = frappe.whitelist(allow_guest=True, methods=["POST"])(verify_portal_otp)
        get_customer_portal_summary = frappe.whitelist(allow_guest=True, methods=["POST"])(get_customer_portal_summary)
        update_customer_portal_consents = frappe.whitelist(allow_guest=True, methods=["POST"])(update_customer_portal_consents)
        request_customer_self_export = frappe.whitelist(allow_guest=True, methods=["POST"])(request_customer_self_export)
except ImportError:
    pass
