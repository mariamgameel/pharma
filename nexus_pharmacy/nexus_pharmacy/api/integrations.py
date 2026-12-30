"""Outside systems: public API and webhooks (SRS §9), courier (DEL-05), distributors (PUR-07), nearest branch (DEL-04), support access."""

from __future__ import annotations

import hashlib
import ipaddress
import os
import secrets
import socket
import time
from typing import Any
from urllib.parse import urlparse

import requests

from nexus_pharmacy.api.phase3 import build_distributor_api_order, build_third_party_courier_shipment, sign_webhook_payload
from nexus_pharmacy.api.security import (
    STAFF_ROLES,
    assert_company_access,
    log_audit_event,
    require_role,
    too_many,
)

SCOPES = ("items", "stock", "orders", "sales")
EVENTS = ("sale.created", "sale.returned", "order.updated", "purchase.received")
SUPPORT_ROLE = "Nexus Support Super Admin"
OWNER = ("Pharmacy Owner",)


# Public API: keys are made on the Company form in the back office
def create_api_key(company: str, label: str, scopes: str | list) -> dict[str, str]:
    """A key for another system. It is shown once; only its hash is kept."""
    import frappe

    require_role(OWNER)
    assert_company_access(company)
    wanted = sorted({s.strip() for s in (scopes.split(",") if isinstance(scopes, str) else scopes) if s.strip()})
    if not (label or "").strip() or not wanted or set(wanted) - set(SCOPES):
        frappe.throw(f"Name the key and choose from: {', '.join(SCOPES)}.")
    key = f"nxp_{secrets.token_urlsafe(32)}"
    doc = frappe.get_doc(
        {
            "doctype": "Pharmacy API Key", "company": company, "label": label.strip()[:140], "scopes": ",".join(wanted), "active": 1,
            "key_prefix": key[:10], "key_hash": hashlib.sha256(key.encode()).hexdigest(),
        }
    )
    doc.insert(ignore_permissions=True)
    log_audit_event(action="api_key_created", reference_doctype="Pharmacy API Key", reference_name=str(doc.name), after_data={"company": company, "scopes": wanted})
    return {"name": str(doc.name), "key": key}


def revoke_api_key(name: str) -> dict[str, bool]:
    import frappe

    require_role(OWNER)
    assert_company_access(str(frappe.db.get_value("Pharmacy API Key", name, "company") or ""))
    frappe.db.set_value("Pharmacy API Key", name, "active", 0)
    log_audit_event(action="api_key_revoked", reference_doctype="Pharmacy API Key", reference_name=name)
    return {"revoked": True}


def _api_company(scope: str) -> str:
    """The company behind the caller's key, which must allow this kind of data."""
    import frappe

    caller = getattr(frappe.local, "request_ip", "") or "unknown"
    digest = hashlib.sha256((frappe.get_request_header("X-Pharmacy-Key") or "").encode()).hexdigest()
    row = frappe.db.get_value("Pharmacy API Key", {"key_hash": digest, "active": 1}, ["name", "company", "scopes"], as_dict=True)
    if not row:
        if too_many(f"api_wrong_key:{caller}", 20, 3600):
            frappe.throw("Too many wrong keys. Try again later.", frappe.PermissionError)
        frappe.throw("The key is missing or wrong.", frappe.AuthenticationError)
    if scope not in str(row["scopes"]).split(","):
        frappe.throw(f"This key may not read {scope}.", frappe.PermissionError)
    if too_many(f"api_key:{row['name']}", 600, 60):
        frappe.throw("Too many requests. Wait a minute.", frappe.PermissionError)
    frappe.db.set_value("Pharmacy API Key", row["name"], "last_used_at", frappe.utils.now(), update_modified=False)
    return str(row["company"])


PUBLIC_SQL = {
    "items": """SELECT i.name AS item_code, i.brand_name_en, i.brand_name_ar, i.generic_scientific_name, i.dosage_form, i.atc_code, i.is_rx_only,
        i.regulated_public_price, i.disabled, i.modified FROM `tabItem` i WHERE i.is_stock_item = 1 AND i.modified >= %(since)s
        ORDER BY i.modified, i.name LIMIT %(size)s OFFSET %(skip)s""",
    "stock": """SELECT b.item_code, b.warehouse, b.actual_qty, b.modified FROM `tabBin` b JOIN `tabWarehouse` w ON w.name = b.warehouse
        WHERE w.company = %(company)s AND b.modified >= %(since)s ORDER BY b.modified, b.name LIMIT %(size)s OFFSET %(skip)s""",
    "orders": """SELECT o.name, o.channel, o.status, o.branch_warehouse, o.delivery_fee, o.cod_amount, o.paid_online, o.creation, o.modified
        FROM `tabDelivery Order` o WHERE o.company = %(company)s AND o.modified >= %(since)s ORDER BY o.modified, o.name LIMIT %(size)s OFFSET %(skip)s""",
    # No customer: what someone buys at a pharmacy is health data.
    "sales": """SELECT p.name, p.posting_date, p.branch_warehouse, p.is_return, p.base_net_total, p.base_grand_total, p.tax_authority_uuid, p.modified
        FROM `tabPOS Invoice` p WHERE p.company = %(company)s AND p.docstatus = 1 AND p.modified >= %(since)s
        ORDER BY p.modified, p.name LIMIT %(size)s OFFSET %(skip)s""",
}


def _public_list(kind: str, since: str | None, page: int, page_size: int) -> dict[str, Any]:
    import frappe
    from frappe.utils import get_datetime

    company = _api_company(kind)
    size, number, start = 0, 0, None
    try:
        size, number = min(200, max(1, int(page_size))), max(1, int(page))
        start = get_datetime(since) if since else None
    except Exception:
        frappe.throw("since must be a date, and page and page_size whole numbers.")
    params = {"company": company, "since": str(start or "2000-01-01 00:00:00"), "size": size + 1, "skip": (number - 1) * size}
    rows = [dict(r) for r in frappe.db.sql(PUBLIC_SQL[kind], params, as_dict=True)]
    return {"company": company, "page": number, "has_more": len(rows) > size, "data": rows[:size]}


def public_items(since: str | None = None, page: int = 1, page_size: int = 100) -> dict[str, Any]:
    return _public_list("items", since, page, page_size)


def public_stock(since: str | None = None, page: int = 1, page_size: int = 100) -> dict[str, Any]:
    return _public_list("stock", since, page, page_size)


def public_orders(since: str | None = None, page: int = 1, page_size: int = 100) -> dict[str, Any]:
    return _public_list("orders", since, page, page_size)


def public_sales(since: str | None = None, page: int = 1, page_size: int = 100) -> dict[str, Any]:
    return _public_list("sales", since, page, page_size)


# Webhooks
def public_address(url: str) -> bool:
    """https, and every address behind the name is on the internet, so a webhook can't reach our own network."""
    parts = urlparse(url or "")
    try:
        if parts.scheme != "https" or not parts.hostname or parts.username or (parts.port or 443) != 443:
            return False
        found = {info[4][0] for info in socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)}
    except (OSError, ValueError):
        return False
    return bool(found) and all(ipaddress.ip_address(str(a).split("%")[0]).is_global for a in found)


def save_webhook(company: str, url: str, events: str | list) -> dict[str, str]:
    """Tell another system when something happens. The signing secret is shown once."""
    import frappe

    require_role(OWNER)
    assert_company_access(company)
    wanted = sorted({e.strip() for e in (events.split(",") if isinstance(events, str) else events) if e.strip()})
    if not wanted or set(wanted) - set(EVENTS):
        frappe.throw(f"Choose from: {', '.join(EVENTS)}.")
    if not public_address(url):
        frappe.throw("The address must start with https and be reachable from the internet.")
    secret = secrets.token_urlsafe(32)
    doc = frappe.get_doc({"doctype": "Pharmacy Webhook", "company": company, "url": url.strip(), "events": ",".join(wanted), "secret": secret, "active": 1})
    doc.insert(ignore_permissions=True)
    log_audit_event(action="webhook_saved", reference_doctype="Pharmacy Webhook", reference_name=str(doc.name), after_data={"url": url, "events": wanted})
    return {"name": str(doc.name), "secret": secret}


def stop_webhook(name: str) -> dict[str, bool]:
    import frappe

    require_role(OWNER)
    assert_company_access(str(frappe.db.get_value("Pharmacy Webhook", name, "company") or ""))
    frappe.db.set_value("Pharmacy Webhook", name, "active", 0)
    log_audit_event(action="webhook_stopped", reference_doctype="Pharmacy Webhook", reference_name=name)
    return {"stopped": True}


def announce(company: str, event: str, payload: dict[str, Any]) -> None:
    """Queue the event for every webhook that asked for it, once the document is saved."""
    import frappe

    for hook in frappe.get_all("Pharmacy Webhook", filters={"company": company, "active": 1}, fields=["name", "events"]):
        if event in str(hook["events"]).split(","):
            frappe.enqueue("nexus_pharmacy.api.integrations.deliver_webhook", queue="short", enqueue_after_commit=True, name=hook["name"], event_name=event, payload=payload)


def deliver_webhook(name: str, event_name: str, payload: dict[str, Any]) -> bool:
    import frappe

    hook: Any = frappe.get_doc("Pharmacy Webhook", name)
    if not hook.active:
        return False
    signed, answer = sign_webhook_payload(hook.get_password("secret"), event_name, payload), "no answer"
    for wait in (0, 2, 10):
        time.sleep(wait)
        if not public_address(hook.url):
            answer = "address not allowed"
            break
        try:
            resp = requests.post(hook.url, data=signed["body"].encode(), headers=signed["headers"], timeout=10, allow_redirects=False)
            answer = f"HTTP {resp.status_code}"
            if resp.ok:
                frappe.db.set_value("Pharmacy Webhook", name, {"last_status": answer, "failures": 0})
                return True
        except requests.RequestException as exc:
            answer = type(exc).__name__
    failures = int(hook.failures or 0) + 1
    frappe.db.set_value("Pharmacy Webhook", name, {"last_status": answer, "failures": failures, "active": int(failures < 20)})
    return False


def on_sale(doc, method=None) -> None:
    announce(doc.company, "sale.returned" if doc.get("is_return") else "sale.created", {"name": doc.name, "branch": doc.get("branch_warehouse"), "total": float(doc.grand_total or 0), "currency": doc.currency})


def on_order(doc, method=None) -> None:
    before = doc.get_doc_before_save()
    if before is None or before.status != doc.status:
        announce(doc.company, "order.updated", {"name": doc.name, "status": doc.status, "branch": doc.get("branch_warehouse")})


def on_purchase(doc, method=None) -> None:
    announce(doc.company, "purchase.received", {"name": doc.name, "supplier": doc.supplier, "warehouse": doc.get("set_warehouse")})


# Distributors and couriers
def send_order_to_distributor(po: Any) -> dict[str, Any]:
    """Send an approved order to the distributor's own ordering service (PUR-07). The caller has checked who asks."""
    import frappe
    from frappe.utils import now

    base, key = os.getenv("DISTRIBUTOR_API_URL", "").strip(), os.getenv("DISTRIBUTOR_API_KEY", "").strip()
    supplier = frappe.db.get_value("Supplier", po.supplier, ["distributor_code", "distributor_account_no"], as_dict=True) or {}
    if not base or not key:
        return {"status": "not_configured", "reason": "No distributor service is set up on the server."}
    if not supplier.get("distributor_code") or not supplier.get("distributor_account_no"):
        return {"status": "failed", "reason": f"Fill in the distributor code and our account number of {po.supplier}."}
    if po.docstatus != 1:
        return {"status": "failed", "reason": "Approve the order first."}
    if po.get("distributor_reference"):
        return {"status": "sent", "reference": po.distributor_reference}
    if not public_address(base):
        return {"status": "failed", "reason": "The distributor's address isn't allowed."}
    lines = [{"gtin": frappe.db.get_value("Item", r.item_code, "egs_gs1_item_code") or "", "item_code": r.item_code, "qty": r.qty, "bonus_qty": r.get("bonus_qty") or 0} for r in po.items]
    body = build_distributor_api_order(supplier["distributor_code"], supplier["distributor_account_no"], po.name, lines)
    try:
        resp = requests.post(base, json=body, headers={"Authorization": f"Bearer {key}", "Idempotency-Key": po.name}, timeout=30, allow_redirects=False)
        data = resp.json() if resp.ok else {}
    except (requests.RequestException, ValueError):
        return {"status": "failed", "reason": "The distributor can't be reached."}
    if not resp.ok:
        return {"status": "failed", "reason": f"The distributor refused the order (HTTP {resp.status_code})."}
    reference = str(data.get("orderNumber") or data.get("reference") or data.get("id") or "accepted")[:140]
    frappe.db.set_value("Purchase Order", po.name, {"distributor_reference": reference, "sent_to_supplier_at": now()})
    log_audit_event(action="purchase_order_sent", reference_doctype="Purchase Order", reference_name=po.name, after_data={"channel": "distributor", "reference": reference})
    return {"status": "sent", "reference": reference}


def _order(name: str) -> Any:
    """By its own number or the one the till gave it."""
    import frappe

    found = name if frappe.db.exists("Delivery Order", name) else frappe.db.get_value("Delivery Order", {"till_order_id": name}, "name")
    if not found:
        frappe.throw("This order was not found. Sync the till first.")
    doc = frappe.get_doc("Delivery Order", str(found), for_update=True)
    assert_company_access(str(doc.get("company") or ""))
    return doc


def send_to_courier(order: str, city: str) -> dict[str, Any]:
    """Hand a confirmed order to Bosta instead of an own driver (DEL-05)."""
    import frappe

    require_role(STAFF_ROLES)
    doc = _order(order)
    key = os.getenv("BOSTA_API_KEY", "").strip()
    if not key:
        return {"status": "not_configured", "reason": "No courier is set up on the server."}
    if doc.get("courier_tracking_no"):
        return {"status": "sent", "tracking_no": doc.courier_tracking_no}
    if doc.status != "Confirmed" or not doc.delivery_address or not city.strip():
        frappe.throw("Only a confirmed order with an address and a city can go to the courier.")
    codes = [r.item_code for r in doc.items]
    if frappe.db.count("Item", {"name": ["in", codes], "storage_condition": ["in", ["Refrigerated (2-8C)", "Frozen (-20C)"]]}):
        frappe.throw("This order has cold-chain medicine. Send it with your own driver.")
    if frappe.db.count("Item", {"name": ["in", codes], "controlled_drug_schedule": ["not in", ["None", ""]]}):
        frappe.throw("This order has a controlled medicine. Send it with your own driver.")
    person = str(frappe.db.get_value("Customer", doc.customer, "customer_name") or "Customer")
    body = build_third_party_courier_shipment("bosta_egypt", str(doc.name), person, str(doc.contact_phone or ""), str(doc.delivery_address), float(doc.cod_amount or 0))
    first, _, last = person.partition(" ")
    body["receiver"] = {"firstName": first, "lastName": last or first, "phone": str(doc.contact_phone or "")}
    body["dropOffAddress"]["city"] = city.strip()[:60]
    body.pop("provider")
    try:
        resp = requests.post("https://app.bosta.co/api/v2/deliveries", json=body, headers={"Authorization": key}, timeout=20)
        data = (resp.json() or {}).get("data") or {} if resp.ok else {}
    except (requests.RequestException, ValueError):
        return {"status": "failed", "reason": "The courier can't be reached."}
    if not data.get("trackingNumber"):
        return {"status": "failed", "reason": "The courier refused the order."}
    tracking = str(data["trackingNumber"])
    # Not a save(): the till's own copy of the order must not look changed by somebody else.
    frappe.db.set_value("Delivery Order", doc.name, {"courier": "Bosta", "courier_tracking_no": tracking, "courier_status": "Created"}, update_modified=False)
    log_audit_event(action="order_sent_to_courier", reference_doctype="Delivery Order", reference_name=str(doc.name), after_data={"courier": "Bosta", "tracking": tracking})
    return {"status": "sent", "tracking_no": tracking}


def check_courier(order: str) -> dict[str, Any]:
    """Where the courier says the parcel is."""
    import frappe

    require_role(STAFF_ROLES)
    doc = _order(order)
    key = os.getenv("BOSTA_API_KEY", "").strip()
    if not key or not doc.get("courier_tracking_no"):
        return {"status": doc.get("courier_status") or "", "tracking_no": doc.get("courier_tracking_no") or ""}
    try:
        resp = requests.get(f"https://app.bosta.co/api/v2/deliveries/business/{doc.courier_tracking_no}", headers={"Authorization": key}, timeout=15)
        state = (((resp.json() or {}).get("data") or {}).get("state") or {}).get("value") if resp.ok else None
    except (requests.RequestException, ValueError, AttributeError):
        state = None
    if state:
        frappe.db.set_value("Delivery Order", doc.name, "courier_status", str(state)[:140], update_modified=False)
    return {"status": str(state or doc.get("courier_status") or ""), "tracking_no": doc.courier_tracking_no}


def nearest_branch_with_stock(company: str, items: dict[str, float], zone_name: str = "") -> str | None:
    """The closest branch that has everything (DEL-04). Distances are the ones filled in per delivery area and branch."""
    import frappe
    from nexus_pharmacy.api.delivery import route_order_to_nearest_branch
    from nexus_pharmacy.api.till_catalog import sellable_batches

    areas = frappe.get_all(
        "Delivery Zone", filters={"company": company, "active": 1, **({"zone_name": zone_name} if zone_name else {})}, fields=["branch_warehouse", "distance_km"], order_by="distance_km"
    )
    branches: dict[str, dict[str, Any]] = {}
    for a in areas:
        branches.setdefault(a["branch_warehouse"], {"name": a["branch_warehouse"], "distance_km": float(a["distance_km"] or 0)})
    if not branches or not items:
        return None
    owner = dict(frappe.get_all("Batch", filters={"item": ["in", list(items)]}, fields=["name", "item"], as_list=True))
    for b in branches.values():
        stock: dict[str, float] = {}
        for batch, qty in sellable_batches(b["name"]).items():
            if batch in owner:
                stock[owner[batch]] = stock.get(owner[batch], 0.0) + float(qty)
        b["stock"] = stock
    best = route_order_to_nearest_branch(items, list(branches.values()))
    return best["name"] if best else None


def suggest_branch(order: str) -> dict[str, Any]:
    """For an order this branch can't fill: which one can."""
    import frappe

    require_role(STAFF_ROLES)
    doc = _order(order)
    needed: dict[str, float] = {}
    for r in doc.items:
        needed[r.item_code] = needed.get(r.item_code, 0.0) + float(r.qty or 0)
    zone = frappe.db.get_value("Delivery Zone", {"company": doc.company, "branch_warehouse": doc.branch_warehouse, "active": 1}, "zone_name") if doc.branch_warehouse else ""
    return {"branch": nearest_branch_with_stock(doc.company, needed, str(zone or "")) or nearest_branch_with_stock(doc.company, needed), "current": doc.branch_warehouse}


def move_order(order: str, branch: str) -> dict[str, str]:
    """Give an order to another branch, where it is dispensed and delivered from."""
    import frappe

    require_role(STAFF_ROLES)
    doc = _order(order)
    if doc.status not in ("New", "Rx Review", "Confirmed"):
        frappe.throw("This order is already on its way.")
    if frappe.db.get_value("Warehouse", {"name": branch, "company": doc.company, "is_group": 0, "disabled": 0}, "name") is None:
        frappe.throw("This branch was not found.")
    before = doc.branch_warehouse
    doc.branch_warehouse = branch
    for r in doc.items:
        r.batch_no = None  # the other branch picks its own
    doc.save(ignore_permissions=True)
    log_audit_event(action="order_moved", reference_doctype="Delivery Order", reference_name=str(doc.name), before_data={"branch": before}, after_data={"branch": branch})
    return {"name": str(doc.name), "branch": branch}


# Support access with the owner's consent (SRS §3)
def grant_support_access(company: str, support_user: str, hours: int, reason: str) -> dict[str, str]:
    """The owner lets a support person in for a limited time. Without this they can open nothing."""
    import frappe
    from frappe.utils import add_to_date, now_datetime

    person = require_role(OWNER)
    assert_company_access(company)
    length = int(hours)
    if not 1 <= length <= 72 or not (reason or "").strip():
        frappe.throw("Give a reason and between 1 and 72 hours.")
    if SUPPORT_ROLE not in frappe.get_roles(support_user) or support_user == "Administrator":
        frappe.throw(f"{support_user} is not a support person.")
    doc = frappe.get_doc(
        {
            "doctype": "Support Access Grant", "company": company, "support_user": support_user, "reason": reason.strip()[:500], "granted_by": person,
            "expires_at": add_to_date(now_datetime(), hours=length),
        }
    )
    doc.insert(ignore_permissions=True)
    if not frappe.db.exists("User Permission", {"user": support_user, "allow": "Company", "for_value": company}):
        frappe.get_doc({"doctype": "User Permission", "user": support_user, "allow": "Company", "for_value": company}).insert(ignore_permissions=True)
    log_audit_event(action="support_access_granted", reference_doctype="Support Access Grant", reference_name=str(doc.name), after_data={"to": support_user, "hours": length, "reason": reason[:200]})
    return {"name": str(doc.name), "expires_at": str(doc.get("expires_at"))}


def _close_grant(row: dict[str, Any]) -> None:
    import frappe
    from frappe.utils import now_datetime

    still = frappe.db.exists("Support Access Grant", {"support_user": row["support_user"], "company": row["company"], "revoked": 0, "expires_at": [">", now_datetime()]})
    if not still:
        for name in frappe.get_all("User Permission", filters={"user": row["support_user"], "allow": "Company", "for_value": row["company"]}, pluck="name"):
            frappe.delete_doc("User Permission", name, ignore_permissions=True)


def revoke_support_access(name: str) -> dict[str, bool]:
    import frappe

    require_role(OWNER)
    row: Any = frappe.db.get_value("Support Access Grant", name, ["company", "support_user"], as_dict=True)
    assert_company_access(str((row or {}).get("company") or ""))
    frappe.db.set_value("Support Access Grant", name, "revoked", 1)
    _close_grant(row)
    log_audit_event(action="support_access_stopped", reference_doctype="Support Access Grant", reference_name=name)
    return {"revoked": True}


def close_expired_support_access() -> None:
    """Hourly: mark finished grants and take their company away again."""
    import frappe
    from frappe.utils import now_datetime

    for row in frappe.get_all("Support Access Grant", filters={"revoked": 0, "expires_at": ["<=", now_datetime()]}, fields=["name", "company", "support_user"]):
        frappe.db.set_value("Support Access Grant", row["name"], "revoked", 1)
        _close_grant(row)


def check_support_access() -> None:
    """Runs on every signed-in request (auth_hooks). A support person needs an owner's consent that still counts."""
    import frappe
    from frappe.utils import now_datetime

    user = frappe.session.user
    if user in ("Guest", "Administrator") or SUPPORT_ROLE not in frappe.get_roles(user) or "Pharmacy Owner" in frappe.get_roles(user):
        return
    path = str(getattr(frappe.local.request, "path", "") or "")
    if path in ("/login", "/api/method/login", "/api/method/logout") or path.startswith("/assets/"):
        return
    grants = frappe.get_all(
        "Support Access Grant", filters={"support_user": user, "revoked": 0, "expires_at": [">", now_datetime()]}, fields=["name", "company", "last_access_at"]
    )
    if not grants:
        frappe.throw("The pharmacy's owner has not allowed support access, or it has ended.", frappe.PermissionError)
    for g in grants:
        if not g["last_access_at"] or (now_datetime() - g["last_access_at"]).total_seconds() > 600:
            frappe.db.set_value("Support Access Grant", g["name"], "last_access_at", now_datetime(), update_modified=False)
            log_audit_event(action="support_access_used", reference_doctype="Support Access Grant", reference_name=g["name"], after_data={"company": g["company"], "path": path[:140]})
            frappe.db.commit()


# ZATCA onboarding from the Company form (CMP-SA-01)
def onboard_zatca(company: str, otp: str, environment: str = "sandbox") -> dict[str, Any]:
    """Ask for the certificate a company needs to send invoices to ZATCA, with the one-time code from the Fatoora portal."""
    import frappe
    from nexus_pharmacy.api.insurance import _saudi_url
    from nexus_pharmacy.api.security import service_headers

    require_role(OWNER)
    assert_company_access(company)
    vat = str(frappe.db.get_value("Company", company, "tax_id") or "")
    base = _saudi_url(company)
    try:
        csr = requests.post(
            f"{base}/api/v1/zatca/onboarding/csr", headers=service_headers(), timeout=30,
            json={"org_name": company, "vat_no": vat, "branch_name": "Main", "serial_number": f"1-Nexus|2-PharmaOS|3-{company}", "environment": environment},
        )
        if not csr.ok:
            return {"status": "failed", "reason": str(csr.json().get("detail"))[:300]}
        done = requests.post(f"{base}/api/v1/zatca/onboarding/csid", json={"csr_base64": csr.json()["csr_base64"], "otp": otp, "stage": "compliance"}, headers=service_headers(), timeout=30)
        body = done.json()
    except (requests.RequestException, ValueError, KeyError):
        return {"status": "failed", "reason": "The Saudi service can't be reached."}
    log_audit_event(action="zatca_onboarding", reference_doctype="Company", reference_name=company, after_data={"ok": done.ok, "environment": environment})
    # The certificate's secret stays in the service.
    return {"status": str(body.get("status") or ("issued" if done.ok else "failed")), "reason": "" if done.ok else str(body.get("detail"))[:300]}


def scheduled_reconciliation() -> dict[str, Any]:
    """Daily for each Saudi company: packs sold here against what the RSD service recorded; a difference is shown to the managers (CMP-SA-02)."""
    from datetime import timedelta

    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.notifications import send_role_notification

    day, out = getdate() - timedelta(days=1), {}
    for company in frappe.get_all("Company", filters={"country_pack": "Saudi Arabia"}, pluck="name"):
        row = frappe.db.sql(RSD_DAY, {"company": company, "day": day}, as_dict=True)[0]
        packs, sent = int(row["packs"] or 0), int(row["sent"] or 0)
        out[company] = {"packs": packs, "sent": sent}
        if packs > sent:
            send_role_notification(
                event_type="eta_submission_failed", subject=f"Track and trace: {packs - sent} pack(s) not reported", company=company, reference_doctype="Company", reference_name=company,
                message=f"On {day} {packs} serialised pack(s) were sold or taken back at {company}; {sent} were accepted by the RSD service. Open the track and trace report.",
            )
    # Germany: packs verified while the FMD service was offline
    from nexus_pharmacy.api.security import service_headers, validate_service_url

    for row in frappe.get_all("Company", filters={"country_pack": "Germany"}, fields=["name", "eu_service_url"]):
        base = validate_service_url(str(row["eu_service_url"] or os.getenv("EU_SERVICE_URL", "http://eu-service:8040")))
        try:
            requests.post(f"{base}/api/v1/eu/fmd/flush-offline", params={"tenant_id": row["name"]}, headers=service_headers(), timeout=30)
        except requests.RequestException:
            frappe.log_error(title=f"FMD offline packs of {row['name']}")
    return out


RSD_DAY = """SELECT COUNT(*) AS packs, SUM(CASE WHEN EXISTS (SELECT 1 FROM `tabCompliance Message Queue` m WHERE m.message_type = 'SFDA RSD'
        AND m.reference_name = pi.name AND m.status = 'Accepted') THEN 1 ELSE 0 END) AS sent
    FROM `tabPOS Invoice Item` pii JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
    WHERE pi.company = %(company)s AND pi.docstatus = 1 AND pi.posting_date = %(day)s AND COALESCE(pii.gs1_serial_no, '') != ''"""


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        create_api_key = frappe.whitelist(methods=["POST"])(create_api_key)
        revoke_api_key = frappe.whitelist(methods=["POST"])(revoke_api_key)
        save_webhook = frappe.whitelist(methods=["POST"])(save_webhook)
        stop_webhook = frappe.whitelist(methods=["POST"])(stop_webhook)
        send_to_courier = frappe.whitelist(methods=["POST"])(send_to_courier)
        check_courier = frappe.whitelist(methods=["POST"])(check_courier)
        suggest_branch = frappe.whitelist(methods=["POST"])(suggest_branch)
        move_order = frappe.whitelist(methods=["POST"])(move_order)
        grant_support_access = frappe.whitelist(methods=["POST"])(grant_support_access)
        revoke_support_access = frappe.whitelist(methods=["POST"])(revoke_support_access)
        onboard_zatca = frappe.whitelist(methods=["POST"])(onboard_zatca)
        # Another system can't sign in; its key is checked instead.
        public_items = frappe.whitelist(allow_guest=True, methods=["POST"])(public_items)
        public_stock = frappe.whitelist(allow_guest=True, methods=["POST"])(public_stock)
        public_orders = frappe.whitelist(allow_guest=True, methods=["POST"])(public_orders)
        public_sales = frappe.whitelist(allow_guest=True, methods=["POST"])(public_sales)
except ImportError:
    pass
