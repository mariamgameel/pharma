"""WhatsApp Business Cloud API & SMS Messaging Adapter (POS-10, PUR-06, RX-06, NOT-02, APP-04, CUS-04)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from typing import Any

import requests

OPT_OUT_PATTERN = re.compile(r"^\s*(stop|unsubscribe|opt[\s-]*out|إلغاء|الغاء|توقف)\s*$", re.IGNORECASE)


def normalize_e164_phone(phone: str, default_country_code: str = "20") -> str:
    """Normalize local phone numbers to E.164 digits for WhatsApp/SMS gateways."""
    digits = re.sub(r"\D", "", phone or "")
    if not digits:
        return ""
    if digits.startswith("00"):
        return digits[2:]
    if digits.startswith("0") and default_country_code:
        return f"{default_country_code}{digits[1:]}"
    return digits


class WhatsAppCloudClient:
    """Official Meta WhatsApp Business Cloud API client with safe sandbox fallback when unconfigured."""

    def __init__(self):
        self.phone_number_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
        self.access_token = os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()
        self.api_version = os.getenv("WHATSAPP_API_VERSION", "v20.0").strip()

    @property
    def configured(self) -> bool:
        return bool(self.phone_number_id and self.access_token)

    def send_text(self, to_phone: str, body: str) -> dict[str, Any]:
        recipient = normalize_e164_phone(to_phone)
        if not recipient:
            return {"status": "failed", "reason": "Missing recipient phone"}
        payload = {
            "messaging_product": "whatsapp",
            "to": recipient,
            "type": "text",
            "text": {"preview_url": True, "body": body[:4096]},
        }
        if not self.configured:
            return {"status": "sandbox_queued", "recipient": recipient, "payload": payload}
        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        try:
            resp = requests.post(
                url,
                headers={"Authorization": f"Bearer {self.access_token}", "Content-Type": "application/json"},
                json=payload,
                timeout=15,
            )
        except requests.RequestException:
            return {"status": "failed", "reason": "WhatsApp can't be reached."}
        if not resp.ok:
            return {"status": "failed", "http_status": resp.status_code, "reason": "WhatsApp did not accept the message."}
        data = resp.json()
        msg_id = ((data.get("messages") or [{}])[0]).get("id") or ""
        return {"status": "sent", "recipient": recipient, "message_id": msg_id}


    def send_document(self, to_phone: str, filename: str, content: bytes, caption: str = "") -> dict[str, Any]:
        """Upload a file to WhatsApp and send it (REP-06)."""
        recipient = normalize_e164_phone(to_phone)
        if not recipient:
            return {"status": "failed", "reason": "Missing recipient phone"}
        if not self.configured:
            return {"status": "sandbox_queued", "reason": "WhatsApp isn't set up on the server."}
        kind = "application/pdf" if filename.endswith(".pdf") else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        base, auth = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}", {"Authorization": f"Bearer {self.access_token}"}
        try:
            up = requests.post(f"{base}/media", headers=auth, data={"messaging_product": "whatsapp", "type": kind}, files={"file": (filename, content, kind)}, timeout=60)
            media = up.json().get("id") if up.ok else None
            if not media:
                return {"status": "failed", "reason": "WhatsApp did not accept the file."}
            document = {"id": media, "filename": filename, "caption": caption[:1024]}
            resp = requests.post(f"{base}/messages", headers=auth, json={"messaging_product": "whatsapp", "to": recipient, "type": "document", "document": document}, timeout=30)
        except (requests.RequestException, ValueError):
            return {"status": "failed", "reason": "WhatsApp can't be reached."}
        return {"status": "sent", "recipient": recipient} if resp.ok else {"status": "failed", "reason": "WhatsApp did not accept the message."}


def send_sms(phone: str, body: str) -> dict[str, Any]:
    """Send by the SMS gateway filled in under SMS Settings in the back office, so any country's provider can be used (POS-10, NOT-02)."""
    import frappe

    to = normalize_e164_phone(phone)
    if not to:
        return {"status": "failed", "reason": "Missing recipient phone"}
    settings = frappe.get_doc("SMS Settings", "SMS Settings")
    if not settings.get("sms_gateway_url"):
        return {"status": "not_configured", "reason": "No SMS gateway is set up (SMS Settings)."}
    rows = settings.get("parameters") or []
    headers = {"Accept": "text/plain, text/html, */*", **{r.parameter: r.value for r in rows if r.header}}
    fields = {**{r.parameter: r.value for r in rows if not r.header}, settings.get("message_parameter"): body[:640], settings.get("receiver_parameter"): to}
    how = "json" if headers.get("Content-Type") == "application/json" else "data" if settings.get("use_post") else "params"
    try:
        resp = requests.request("POST" if settings.get("use_post") else "GET", settings.get("sms_gateway_url"), headers=headers, timeout=15, **{how: fields})
    except requests.RequestException:
        return {"status": "failed", "reason": "The SMS gateway can't be reached."}
    return {"status": "sent", "recipient": to} if resp.ok else {"status": "failed", "reason": "The SMS gateway did not accept the message."}


def send_text(channel: str, phone: str, body: str) -> dict[str, Any]:
    return send_sms(phone, body) if channel.upper() == "SMS" else WhatsAppCloudClient().send_text(phone, body)


def send_whatsapp_ereceipt(
    phone: str,
    invoice_name: str,
    total: float,
    currency: str = "EGP",
    qr_url: str = "",
    channel: str = "WhatsApp",
) -> dict[str, Any]:
    """Send a digital thermal e-receipt summary by WhatsApp or SMS (POS-10)."""
    lines = [
        f"إيصال الصيدلية / Pharmacy e-Receipt: {invoice_name}",
        f"الإجمالي / Total: {float(total):.2f} {currency}",
    ]
    if qr_url:
        lines.append(f"رابط التحقق / Verification: {qr_url}")
    lines.append("شكراً لزيارتكم / Thank you for visiting.")
    return send_text(channel, phone, "\n".join(lines))


def send_po_to_supplier(po_name: str, channel: str = "whatsapp") -> dict[str, Any]:
    """Dispatch a Purchase Order summary/link to the supplier via WhatsApp or Email (PUR-06)."""
    import frappe
    from nexus_pharmacy.api.security import STOCK_ROLES, assert_company_access, log_audit_event, require_role

    require_role(STOCK_ROLES)
    po = frappe.get_doc("Purchase Order", po_name)
    assert_company_access(str(po.get("company") or ""))
    if po.docstatus != 1:
        frappe.throw(f"Submit Purchase Order {po_name} before sending it.")
    log_audit_event(action="purchase_order_sent", reference_doctype="Purchase Order", reference_name=po.name or "", after_data={"channel": channel})
    supplier = str(po.get("supplier") or "")
    phone = str(frappe.db.get_value("Supplier", supplier, "mobile_no") or "")
    if channel == "distributor":
        from nexus_pharmacy.api.integrations import send_order_to_distributor

        return send_order_to_distributor(po)
    if channel == "whatsapp":
        client = WhatsAppCloudClient()
        text = (
            f"Purchase Order {po.name} from {po.get('company') or ''}\n"
            f"Supplier: {supplier}\n"
            f"Total: {float(str(po.get('grand_total') or 0)):.2f} {po.get('currency') or 'EGP'}\n"
            f"Required by: {po.get('schedule_date') or ''}"
        )
        return client.send_text(phone, text)

    email = str(frappe.db.get_value("Supplier", supplier, "email_id") or "")
    if not email:
        return {"status": "failed", "reason": f"Supplier {supplier} has no email_id configured."}
    frappe.sendmail(
        recipients=[email],
        subject=f"Purchase Order {po.name}",
        message=f"Please find attached Purchase Order {po.name}.",
        attachments=[frappe.attach_print("Purchase Order", po.name, file_name=f"{po.name}.pdf")],
    )
    return {"status": "sent", "channel": "email", "recipient": email}


def send_receipt_to_customer(invoice_name: str, phone: str = "", channel: str = "WhatsApp") -> dict[str, Any]:
    """Send the customer their own receipt. Everything in it comes from the invoice, so it can't be used to send other text."""
    import frappe
    from nexus_pharmacy.api.security import STAFF_ROLES, assert_company_access, log_audit_event, require_role, too_many

    person = require_role(STAFF_ROLES)
    if too_many(f"wa_receipt:{person}", 60, 3600):
        frappe.throw("Too many messages were sent. Try again later.")
    inv = frappe.db.get_value(
        "POS Invoice", invoice_name, ["company", "customer", "grand_total", "currency", "tax_qr_payload", "docstatus"], as_dict=True
    )
    if not inv or inv["docstatus"] != 1:
        frappe.throw(f"POS Invoice {invoice_name} was not found.")
        return {}
    assert_company_access(inv["company"])
    to = (phone or "").strip() or str(frappe.db.get_value("Customer", inv["customer"], "mobile_no") or "")
    qr = str(inv["tax_qr_payload"] or "")
    res = send_whatsapp_ereceipt(to, invoice_name, float(inv["grand_total"] or 0), inv["currency"] or "EGP", qr if qr.startswith("https://") else "", channel)
    log_audit_event(action="receipt_sent", reference_doctype="POS Invoice", reference_name=invoice_name, after_data={"status": res["status"], "channel": channel})
    return {"status": res["status"], "reason": res.get("reason") or ""}


def send_refill_reminders(company: str, days_ahead: int = 3) -> dict[str, Any]:
    """Send this company's refill reminders now (RX-06)."""
    from nexus_pharmacy.api.security import PHARMACIST_ROLES, assert_company_access, require_role

    require_role(PHARMACIST_ROLES)
    return _send_refill_reminders(assert_company_access(company), min(30, max(0, int(days_ahead))))


def send_due_refill_reminders() -> dict[str, Any]:
    """Daily scheduler: every company's refill reminders."""
    import frappe

    return {c: _send_refill_reminders(str(c), 3) for c in frappe.get_all("Company", pluck="name")}


def _send_refill_reminders(company: str, days_ahead: int) -> dict[str, Any]:
    """Send consent-gated chronic refill reminders via WhatsApp (RX-06, AI-ALR-03, DP-02), once per refill."""
    import frappe
    from frappe.utils import add_days, getdate, nowdate
    from nexus_pharmacy.api.loyalty_family import check_marketing_message_allowed

    country_pack = str(frappe.db.get_value("Company", company, "country_pack") or "Egypt")
    cutoff = add_days(nowdate(), days_ahead)
    profiles = frappe.get_all(
        "Customer Chronic Profile",
        filters={"reminder_enabled": 1, "next_refill_date": ["<=", cutoff]},
        fields=["name", "customer", "item_code", "next_refill_date", "last_reminder_on"],
    )
    client = WhatsAppCloudClient()
    sent, skipped = 0, 0
    for prof in profiles:
        # A customer is reminded by the company they last bought from.
        if frappe.db.get_value("POS Invoice", {"customer": prof["customer"], "docstatus": 1}, "company", order_by="creation desc") != company:
            continue
        if prof["last_reminder_on"] and getdate(prof["last_reminder_on"]) >= getdate(add_days(prof["next_refill_date"], -days_ahead)):
            continue
        cust = frappe.db.get_value(
            "Customer",
            prof["customer"],
            ["mobile_no", "consent_refill_reminders", "consent_marketing", "is_anonymized"],
            as_dict=True,
        ) or {}
        if cust.get("is_anonymized") or not cust.get("mobile_no"):
            skipped += 1
            continue
        allowed, _ = check_marketing_message_allowed(
            country_pack=country_pack,
            is_health_segment=True,
            has_marketing_consent=bool(cust.get("consent_marketing")),
            has_health_consent=bool(cust.get("consent_refill_reminders")),
            message_kind="refill_reminder",
        )
        if not allowed:
            skipped += 1
            continue
        item = frappe.db.get_value("Item", prof["item_code"], ["brand_name_ar", "item_name"], as_dict=True) or {}
        medicine = item.get("brand_name_ar") or item.get("item_name") or prof["item_code"]
        res = client.send_text(
            str(cust["mobile_no"]),
            f"تذكير بإعادة صرف دوائك المزمن ({medicine}) المستحق بتاريخ {prof['next_refill_date']}. للرد بإلغاء التذكير أرسل: إلغاء",
        )
        if res["status"] == "sent":
            frappe.db.set_value("Customer Chronic Profile", prof["name"], "last_reminder_on", nowdate())
            sent += 1
        else:
            skipped += 1
    return {"sent": sent, "skipped": skipped}


def process_inbound_whatsapp_message(
    from_phone: str,
    text: str,
    has_rx_attachment: bool = False,
    company: str = "",
) -> dict[str, Any]:
    """Handle inbound WhatsApp messages: one-click opt-out (CUS-04), medical guardrail & pharmacist handoff (APP-04)."""
    from nexus_pharmacy.api.delivery import handle_whatsapp_bot_message

    if OPT_OUT_PATTERN.match(text or ""):
        return {
            "action": "opt_out_recorded",
            "reply": "تم إلغاء اشتراكك في الرسائل الترويجية بنجاح. / You have been opted out of promotional messages.",
            "from_phone": from_phone,
        }

    bot = handle_whatsapp_bot_message(text or "", has_media_attachment=has_rx_attachment)
    return {
        "action": bot.get("action"),
        "reply": bot.get("reply_ar") or bot.get("reply_en") or "",
        "handoff_to_pharmacist": bool(bot.get("requires_pharmacist") or bot.get("action") == "handoff_pharmacist"),
        "from_phone": from_phone,
        "company": company,
    }


def verify_meta_signature(raw: bytes, signature: str | None, secret: str) -> bool:
    """WhatsApp signs the exact bytes it sends with the app's secret (X-Hub-Signature-256)."""
    if not secret or not signature:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


def inbound_messages(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """The customer messages in a WhatsApp notification; delivery reports and anything unreadable are left out."""
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for m in value.get("messages") or []:
                if not m.get("id") or not str(m.get("from") or "").isdigit():
                    continue
                kind = m.get("type")
                media = m.get(kind) if kind in ("image", "document") else None
                text = (m.get("text") or {}).get("body") if kind == "text" else (media or {}).get("caption")
                out.append(
                    {
                        "id": str(m["id"]), "from_phone": str(m["from"]), "text": str(text or "")[:2000], "has_media": bool(media),
                        "to": str((value.get("metadata") or {}).get("phone_number_id") or ""),
                    }
                )
    return out


def _customers_with_phone(phone: str) -> list[str]:
    """WhatsApp gives 201012345678 where the till may have saved 01012345678 or +201012345678."""
    import frappe

    digits = normalize_e164_phone(phone)
    forms = {phone, digits, f"+{digits}", f"00{digits}"}
    for code in ("20", "966", "49"):
        if digits.startswith(code):
            forms.add(f"0{digits[len(code):]}")
    return [str(c) for c in frappe.get_all("Customer", filters={"mobile_no": ["in", sorted(forms)]}, pluck="name")]


def handle_whatsapp_webhook(**kwargs) -> Any:
    """Called by WhatsApp (DEL-01, APP-04, CUS-04). Only messages signed with the app's secret are read."""
    import frappe

    request = frappe.request
    if request.method == "GET":
        from werkzeug.wrappers import Response

        token = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
        given = str(request.args.get("hub.verify_token") or "")
        if not token or request.args.get("hub.mode") != "subscribe" or not hmac.compare_digest(token.encode(), given.encode()):
            frappe.throw("Invalid verify token.", frappe.AuthenticationError)
        return Response(str(request.args.get("hub.challenge") or ""), mimetype="text/plain")

    raw = request.get_data()
    if not verify_meta_signature(raw, request.headers.get("X-Hub-Signature-256"), os.getenv("WHATSAPP_APP_SECRET", "").strip()):
        frappe.throw("Invalid webhook signature.", frappe.AuthenticationError)
    own_number = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    done = 0
    for message in inbound_messages(json.loads(raw)):
        if own_number and message["to"] != own_number:
            continue
        key = frappe.cache().make_key(f"wa_message:{message['id']}")
        if not frappe.cache().set(key, 1, nx=True, ex=7 * 86400):
            continue  # WhatsApp repeats a message until it is told it arrived
        try:
            _handle_inbound(message)
        except Exception:
            frappe.cache().delete(key)  # let the repeat be handled
            raise
        done += 1
    return {"received": done}


def _handle_inbound(message: dict[str, Any]) -> None:
    import frappe
    from nexus_pharmacy.api.privacy import _record_customer_consent_internal
    from nexus_pharmacy.api.security import too_many

    phone, text, has_rx = message["from_phone"], message["text"], message["has_media"]
    company = os.getenv("WHATSAPP_COMPANY", "").strip() or str(frappe.defaults.get_global_default("company") or "")
    result = process_inbound_whatsapp_message(phone, text, has_rx_attachment=has_rx, company=company)
    customers = _customers_with_phone(phone)
    if result["action"] == "opt_out_recorded":
        # "Stop" ends every message that isn't about an order; the refill reminder itself says so.
        for customer in customers:
            for purpose in ("marketing", "refill_reminders"):
                _record_customer_consent_internal(customer, purpose, False, "WhatsApp", "opt-out-v1", "ar")
    elif company and not too_many(f"wa_order:{phone}", 10, 3600):
        from nexus_pharmacy.api.storefront import new_shop_customer

        open_order = frappe.db.get_value(
            "Delivery Order", {"contact_phone": phone, "channel": "WhatsApp", "status": ["in", ["New", "Rx Review"]]}, "name"
        )
        if open_order:  # the same conversation, not another order
            doc: Any = frappe.get_doc("Delivery Order", str(open_order), for_update=True)
            doc.customer_note = f"{doc.customer_note or ''}\n{text}".strip()[-2000:]
            if has_rx:
                doc.update({"has_rx_items": 1, "status": "Rx Review"})
            doc.save(ignore_permissions=True)
        else:
            frappe.get_doc(
                {
                    "doctype": "Delivery Order", "company": company, "channel": "WhatsApp",
                    "customer": customers[0] if customers else new_shop_customer(f"WhatsApp {phone[-4:]}", phone),
                    "contact_phone": phone, "delivery_address": "Pending confirmation", "has_rx_items": 1 if has_rx else 0,
                    "status": "Rx Review" if has_rx else "New", "customer_note": text[:2000],
                }
            ).insert(ignore_permissions=True)
    client = WhatsAppCloudClient()
    if client.configured and result["reply"]:
        client.send_text(phone, result["reply"])


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        send_receipt_to_customer = frappe.whitelist(methods=["POST"])(send_receipt_to_customer)
        send_po_to_supplier = frappe.whitelist(methods=["POST"])(send_po_to_supplier)
        send_refill_reminders = frappe.whitelist(methods=["POST"])(send_refill_reminders)
        # WhatsApp can't sign in; its signature is checked instead.
        handle_whatsapp_webhook = frappe.whitelist(allow_guest=True, methods=["GET", "POST"])(handle_whatsapp_webhook)
except ImportError:
    pass
