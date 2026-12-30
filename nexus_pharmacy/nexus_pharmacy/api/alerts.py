"""Messages to owners on their phone (NOT-02), push notifications (NOT-03) and marketing to those who agreed (CUS-04)."""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any
from urllib.parse import urlparse

from nexus_pharmacy.api.security import MANAGEMENT_ROLES, STAFF_ROLES, assert_company_access, log_audit_event, permitted_companies, require_role

# Browsers' own push services. A subscription is an address given by a browser, so nothing else is ever called.
PUSH_HOSTS = (".googleapis.com", ".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")
AUDIENCES = ("All", "High spenders", "At risk", "Lost", "New")


def _later(method: str, **arguments) -> None:
    """After the sale is saved, so a slow message never holds up a till."""
    import frappe

    frappe.enqueue(f"nexus_pharmacy.api.alerts.{method}", queue="short", enqueue_after_commit=True, **arguments)


def owners_of(company: str) -> list[dict[str, Any]]:
    """Owners who may see this company. Someone working for one company never hears about another."""
    import frappe

    found = []
    for user in sorted(set(frappe.get_all("Has Role", filters={"role": "Pharmacy Owner", "parenttype": "User"}, pluck="parent"))):
        row = frappe.db.get_value("User", user, ["name", "enabled", "mobile_no"], as_dict=True)
        allowed = permitted_companies(str(user))
        if row and row["enabled"] and (allowed is None or company in allowed):
            found.append(row)
    return found


def alert_owners(company: str, text: str) -> dict[str, int]:
    """Send a short text to the company's owners the way the company chose; "Off" sends none."""
    import frappe
    from nexus_pharmacy.api.messaging import send_text

    channel = str(frappe.db.get_value("Company", company, "owner_alert_channel") or "Off")
    sent = failed = 0
    for owner in owners_of(company):
        push_to_user(owner["name"], company, text)
        if channel == "Off" or not owner["mobile_no"]:
            continue
        ok = send_text(channel, owner["mobile_no"], f"{company}: {text}")["status"] == "sent"
        sent, failed = sent + ok, failed + (not ok)
    return {"sent": sent, "failed": failed}


def discount_pct(list_total: float, charged: float) -> float:
    return round(max(0.0, 100 * (1 - charged / list_total)), 1) if list_total > 0 else 0.0


def on_sale(doc, method=None) -> None:
    """POS Invoice on_submit: tell the owner about an unusually big discount."""
    import frappe

    if doc.get("is_return"):
        return
    limit = float(frappe.db.get_value("Company", doc.company, "owner_alert_discount_pct") or 0)
    full = sum(float(r.get("price_list_rate") or r.get("rate") or 0) * float(r.get("qty") or 0) for r in doc.items)
    given = discount_pct(full, sum(float(r.get("rate") or 0) * float(r.get("qty") or 0) for r in doc.items) - float(doc.get("discount_amount") or 0))
    if limit and given >= limit:
        _later("alert_owners", company=doc.company, text=f"Big discount: {given}% on {doc.name} by {doc.get('till_cashier') or doc.owner}.")


def on_shift_close(doc, method=None) -> None:
    """POS Closing Entry on_submit: tell the owner when the cash is over or short."""
    import frappe

    limit = float(frappe.db.get_value("Company", doc.company, "owner_alert_cash_diff") or 0)
    gap = round(sum(float(r.get("difference") or 0) for r in doc.get("payment_reconciliation") or [] if r.get("mode_of_payment") == "Cash"), 2)
    if limit and abs(gap) >= limit:
        _later("alert_owners", company=doc.company, text=f"Cash {'over' if gap > 0 else 'short'} by {abs(gap):.2f} at {doc.pos_profile} ({doc.get('till_cashier') or doc.user}).")


def daily_summary_text(sales: int, total: float, last_week: float, profit: float, failed_tax: int, currency: str) -> str:
    change = f" ({(total - last_week) / last_week * 100:+.0f}% on last week)" if last_week > 0 else ""
    tax = f" {failed_tax} tax receipt(s) failed." if failed_tax else ""
    return f"Today: {total:.2f} {currency} from {sales} sales{change}. Gross profit {profit:.2f}.{tax}"


def send_daily_owner_summaries() -> int:
    """Every evening: the day's sales for each company that switched owner alerts on."""
    from datetime import date, timedelta

    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.reports import _fetch

    today, done = getdate() or date.today(), 0
    for c in frappe.get_all("Company", filters={"owner_alert_channel": ["in", ["WhatsApp", "SMS"]]}, fields=["name", "default_currency"]):
        try:
            day = (_fetch("sales_by_day", c["name"], today, today, None)["rows"] or [{}])[0]
            before = _fetch("sales_by_day", c["name"], today - timedelta(days=7), today - timedelta(days=7), None)["totals"]
            profit = _fetch("profit_by_branch", c["name"], today, today, None)["totals"]
            bad = frappe.db.count("Compliance Message Queue", {"company": c["name"], "status": ["in", ["Failed", "Rejected"]], "creation": [">=", str(today)]})
            text = daily_summary_text(int(day.get("sales") or 0), float(day.get("total") or 0), before.get("total", 0.0), profit.get("profit", 0.0), bad, c["default_currency"] or "")
            alert_owners(c["name"], text)
            done += 1
        except Exception:
            frappe.log_error(title=f"Daily summary for {c['name']}")
    return done


# Push notifications (NOT-03)
def _push_address(endpoint: str) -> bool:
    url = urlparse(endpoint or "")
    host = (url.hostname or "").lower()
    return url.scheme == "https" and url.port in (None, 443) and any(host.endswith(h) for h in PUSH_HOSTS)


def get_push_key() -> dict[str, str]:
    """The public key a browser needs before it can receive our notifications; empty when push isn't set up."""
    require_role(STAFF_ROLES + ("Delivery Driver",))
    return {"public_key": os.getenv("VAPID_PUBLIC_KEY", "").strip()}


def save_push_subscription(subscription_json: str | dict) -> dict[str, bool]:
    """This browser wants notifications for the signed-in person. On a shared till they go to whoever switched them on last."""
    import frappe

    user = require_role(STAFF_ROLES + ("Delivery Driver",))
    sub = json.loads(subscription_json) if isinstance(subscription_json, str) else subscription_json
    keys = sub.get("keys") or {}
    endpoint = str(sub.get("endpoint") or "")
    if not _push_address(endpoint) or not keys.get("p256dh") or not keys.get("auth") or len(endpoint) > 1000:
        frappe.throw("This browser's notification address can't be used.")
    digest = hashlib.sha256(endpoint.encode()).hexdigest()
    known = frappe.db.get_value("Push Subscription", {"endpoint_hash": digest}, "name")
    doc: Any = frappe.get_doc("Push Subscription", str(known)) if known else frappe.new_doc("Push Subscription")
    doc.update({"user": user, "endpoint": endpoint, "endpoint_hash": digest, "p256dh": str(keys["p256dh"])[:140], "auth": str(keys["auth"])[:140]})
    doc.save(ignore_permissions=True)
    return {"saved": True}


def push_to_user(user: str, title: str, body: str) -> int:
    """Send to every browser this person switched notifications on in. Does nothing until the server has its push keys."""
    import frappe

    key = os.getenv("VAPID_PRIVATE_KEY", "").strip()
    subs = frappe.get_all("Push Subscription", filters={"user": user}, fields=["name", "endpoint", "p256dh", "auth"]) if key else []
    sent = 0
    for s in subs:
        from pywebpush import WebPushException, webpush

        if not _push_address(s["endpoint"]):
            continue
        try:
            webpush(
                subscription_info={"endpoint": s["endpoint"], "keys": {"p256dh": s["p256dh"], "auth": s["auth"]}},
                data=json.dumps({"title": title[:80], "body": body[:200]}), vapid_private_key=key,
                vapid_claims={"sub": os.getenv("VAPID_SUBJECT") or "mailto:admin@example.com"}, timeout=10,
            )
            sent += 1
        except WebPushException as exc:
            if getattr(exc.response, "status_code", None) in (404, 410):  # switched off in that browser
                frappe.delete_doc("Push Subscription", s["name"], ignore_permissions=True)
        except Exception:
            frappe.log_error(title="Push notification not sent")
    return sent


def on_delivery_order(doc, method=None) -> None:
    """Delivery Order on_update: tell a driver about an order that is now theirs, and the owner about a new one."""
    before = doc.get_doc_before_save()
    if doc.get("driver") and (before is None or before.get("driver") != doc.driver):
        _later("push_to_user", user=doc.driver, title="New delivery", body=f"{doc.name}: {str(doc.get('delivery_address') or '')[:120]}")


# Marketing (CUS-04, DP-02, DP-03)
def list_campaigns(company: str) -> list[dict[str, Any]]:
    import frappe

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    return frappe.get_all(
        "Marketing Campaign", filters={"company": company}, order_by="creation desc", limit=50,
        fields=["name", "title", "audience", "channel", "message", "status", "sent_count", "skipped_count", "failed_count"],
    )


def save_campaign(company: str, title: str, message: str, audience: str = "All", channel: str = "WhatsApp") -> dict[str, str]:
    """Write a message to customers. Nothing is sent until a manager approves it."""
    import frappe

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    if not title.strip() or not message.strip() or audience not in AUDIENCES or channel not in ("WhatsApp", "SMS"):
        frappe.throw("Fill in the title, the message, who gets it and how.")
    doc = frappe.get_doc(
        {"doctype": "Marketing Campaign", "company": company, "title": title.strip()[:140], "message": message.strip()[:900], "audience": audience, "channel": channel, "status": "Draft"}
    )
    doc.insert(ignore_permissions=True)
    return {"name": str(doc.name), "status": "Draft"}


def approve_campaign(name: str) -> dict[str, str]:
    """A manager lets the message go out. Each customer's consent is checked when it is sent, not now."""
    import frappe

    person = require_role(MANAGEMENT_ROLES)
    doc: Any = frappe.get_doc("Marketing Campaign", name, for_update=True)
    company = assert_company_access(str(doc.get("company") or ""))
    if doc.status != "Draft":
        frappe.throw("This message was already approved.")
    doc.update({"status": "Approved", "approved_by": person})
    doc.save(ignore_permissions=True)
    log_audit_event(action="campaign_approved", reference_doctype="Marketing Campaign", reference_name=name, after_data={"company": company})
    frappe.enqueue("nexus_pharmacy.api.alerts.send_campaign", queue="long", enqueue_after_commit=True, name=name)
    return {"name": name, "status": "Approved"}


def in_audience(audience: str, days: int | None, visits: int, spend: float, top_spend: float) -> bool:
    """By how recently, how often and how much someone bought. Never by medicine or illness."""
    if audience == "All":
        return True
    if days is None:
        return False
    return {"High spenders": spend > 0 and spend >= top_spend, "New": visits == 1 and days <= 30, "At risk": 60 < days <= 180, "Lost": days > 180}[audience]


def send_campaign(name: str) -> dict[str, int]:
    """In the background: to customers of this company who agreed to marketing, each at most once."""
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.loyalty_family import check_marketing_message_allowed
    from nexus_pharmacy.api.messaging import send_text

    doc: Any = frappe.get_doc("Marketing Campaign", name, for_update=True)
    if doc.status != "Approved":
        return {"sent": 0, "skipped": 0, "failed": 0}
    doc.db_set("status", "Sending", commit=True)
    country = str(frappe.db.get_value("Company", doc.company, "country_pack") or "Egypt")
    rows = [
        dict(r) for r in frappe.db.sql(
            """SELECT pi.customer, MAX(pi.posting_date) AS last_day, COUNT(*) AS visits, SUM(pi.base_grand_total) AS spend
            FROM `tabPOS Invoice` pi WHERE pi.company = %(company)s AND pi.docstatus = 1 AND pi.is_return = 0 AND pi.customer != 'Walk-in Customer'
            GROUP BY pi.customer""", {"company": doc.company}, as_dict=True)
    ]
    spends = sorted((float(r["spend"] or 0) for r in rows), reverse=True)
    top, today = spends[max(0, len(spends) // 10 - 1)] if spends else 0.0, getdate()
    counts = {"sent": 0, "skipped": 0, "failed": 0}
    phones: set[str] = set()
    for r in rows:
        if not in_audience(doc.audience, (today - getdate(r["last_day"])).days, int(r["visits"]), float(r["spend"] or 0), top):
            continue
        c = frappe.db.get_value("Customer", r["customer"], ["mobile_no", "consent_marketing", "is_anonymized"], as_dict=True) or {}
        allowed, _ = check_marketing_message_allowed(
            country_pack=country, is_health_segment=False, has_marketing_consent=bool(c.get("consent_marketing")), has_health_consent=False, message_kind="promotional"
        )
        if not allowed or not c.get("consent_marketing") or c.get("is_anonymized") or not c.get("mobile_no") or c["mobile_no"] in phones:
            counts["skipped"] += 1
            continue
        phones.add(c["mobile_no"])
        ok = send_text(doc.channel, c["mobile_no"], f"{doc.message}\n\nللإلغاء أرسل: إلغاء / To stop, reply: STOP")["status"] == "sent"
        counts["sent" if ok else "failed"] += 1
    frappe.db.set_value("Marketing Campaign", name, {"status": "Sent", **{f"{k}_count": v for k, v in counts.items()}})
    return counts


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_push_key = frappe.whitelist(methods=["POST"])(get_push_key)
        save_push_subscription = frappe.whitelist(methods=["POST"])(save_push_subscription)
        list_campaigns = frappe.whitelist(methods=["POST"])(list_campaigns)
        save_campaign = frappe.whitelist(methods=["POST"])(save_campaign)
        approve_campaign = frappe.whitelist(methods=["POST"])(approve_campaign)
except ImportError:
    pass
