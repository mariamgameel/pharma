"""Online payment: Paymob and Fawry (Egypt), Moyasar and Tap (Saudi Arabia), Stripe (EU) (SRS §9, APP-02)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from typing import Any


SUPPORTED_GATEWAYS = ("paymob", "moyasar", "stripe", "fawry", "tap")
# The gateways of each country, best first. The first one whose key is filled in is used.
COUNTRY_GATEWAYS = {"Egypt": ("paymob", "fawry"), "Saudi Arabia": ("moyasar", "tap"), "Germany": ("stripe",)}
GATEWAY_KEYS = {"paymob": "PAYMOB_SECRET_KEY", "fawry": "FAWRY_SECURITY_KEY", "moyasar": "MOYASAR_SECRET_KEY", "tap": "TAP_SECRET_KEY", "stripe": "STRIPE_SECRET_KEY"}


def build_payment_intent_payload(
    gateway: str,
    amount: float,
    currency: str,
    reference_id: str,
    customer_phone: str = "",
) -> dict[str, Any]:
    """Build a normalized gateway-specific payment intent payload (minor units)."""
    gw = gateway.strip().lower()
    if gw not in SUPPORTED_GATEWAYS:
        raise ValueError(f"Unsupported payment gateway '{gateway}'. Supported: {', '.join(SUPPORTED_GATEWAYS)}")
    amount_minor = int(round(max(0.0, float(amount)) * 100))  # raises on NaN and infinity
    if amount_minor <= 0:
        raise ValueError("Payment amount must be greater than zero.")

    if gw == "paymob":
        return {
            "gateway": "paymob",
            "amount_cents": amount_minor,
            "currency": currency.upper(),
            "merchant_order_id": reference_id,
            "billing_data": {"phone_number": customer_phone or "NA"},
        }
    if gw == "moyasar":
        return {
            "gateway": "moyasar",
            "amount": amount_minor,
            "currency": currency.upper(),
            "description": f"Pharmacy Order {reference_id}",
            "metadata": {"reference_id": reference_id, "phone": customer_phone},
        }
    if gw in ("fawry", "tap"):  # both take the amount in pounds or riyals
        return {"gateway": gw, "amount": amount_minor / 100, "currency": currency.upper(), "reference_id": reference_id, "phone": customer_phone}
    return {
        "gateway": "stripe",
        "amount": amount_minor,
        "currency": currency.lower(),
        "metadata": {"reference_id": reference_id, "phone": customer_phone},
        "automatic_payment_methods": {"enabled": True},
    }


PAYMOB_SIGNED_FIELDS = (
    "amount_cents", "created_at", "currency", "error_occured", "has_parent_transaction", "id", "integration_id",
    "is_3d_secure", "is_auth", "is_capture", "is_refunded", "is_standalone_payment", "is_voided", "order.id", "owner",
    "pending", "source_data.pan", "source_data.sub_type", "source_data.type", "success",
)
STRIPE_TOLERANCE_SECONDS = 300


def _paymob_text(obj: dict, path: str) -> str:
    value: Any = obj
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return str(value).lower() if isinstance(value, bool) else "" if value is None else str(value)


def _same(expected: str, given: Any) -> bool:
    return hmac.compare_digest(expected.encode(), str(given or "").strip().encode())


def verify_gateway_webhook_signature(gateway: str, raw_payload: str, signature: str, secret: str, now_ts: int | None = None) -> bool:
    """Check that a notification really comes from the gateway, each in its own way.

    Stripe: `Stripe-Signature` header (t=..., v1=...). Paymob: HMAC-SHA512 of fixed fields. Moyasar: a secret in the body.
    """
    if not secret:
        return False
    gw = gateway.strip().lower()
    try:
        if gw == "stripe":
            parts = [p.split("=", 1) for p in (signature or "").split(",") if "=" in p]
            stamp = next((v for k, v in parts if k.strip() == "t"), "")
            if not stamp.isdigit() or abs((int(time.time()) if now_ts is None else now_ts) - int(stamp)) > STRIPE_TOLERANCE_SECONDS:
                return False
            expected = hmac.new(secret.encode(), f"{stamp}.{raw_payload}".encode(), hashlib.sha256).hexdigest()
            return any(_same(expected, v) for k, v in parts if k.strip() == "v1")
        body = json.loads(raw_payload)
        if gw == "paymob":
            text = "".join(_paymob_text(body["obj"], f) for f in PAYMOB_SIGNED_FIELDS)
            return _same(hmac.new(secret.encode(), text.encode(), hashlib.sha512).hexdigest(), (signature or "").lower())
        if gw == "moyasar":
            return _same(secret, body.get("secret_token"))
        if gw == "fawry":
            text = "".join(
                str(body.get(k) or "") if k not in ("paymentAmount", "orderAmount") else f"{float(body[k]):.2f}"
                for k in ("fawryRefNumber", "merchantRefNumber", "paymentAmount", "orderAmount", "orderStatus", "paymentMethod", "paymentRefrenceNumber")
            )
            return _same(hashlib.sha256((text + secret).encode()).hexdigest(), body.get("messageSignature"))
        if gw == "tap":
            ref = body.get("reference") or {}
            text = (
                f"x_id{body['id']}x_amount{float(body['amount']):.2f}x_currency{body['currency']}x_gateway_reference{ref.get('gateway') or ''}"
                f"x_payment_reference{ref.get('payment') or ''}x_status{body['status']}x_created{(body.get('transaction') or {}).get('created') or ''}"
            )
            return _same(hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest(), signature)
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    return False


def paid_amount(gateway: str, body: dict[str, Any]) -> dict[str, Any] | None:
    """The order, amount and currency of a completed payment, or None if the notification is about something else."""
    gw = gateway.strip().lower()
    if gw == "stripe":
        if body.get("type") != "payment_intent.succeeded":
            return None
        o = body["data"]["object"]
        return {"order": (o.get("metadata") or {}).get("reference_id"), "minor": o.get("amount_received"), "currency": o.get("currency"), "payment": o.get("id")}
    if gw == "moyasar":
        o = body.get("data") or {}
        if body.get("type") != "payment_paid" or o.get("status") != "paid":
            return None
        return {"order": (o.get("metadata") or {}).get("reference_id"), "minor": o.get("amount"), "currency": o.get("currency"), "payment": o.get("id"), "session": o.get("invoice_id")}
    if gw == "fawry":
        if body.get("orderStatus") != "PAID":
            return None
        return {"order": body.get("merchantRefNumber"), "minor": round(float(body["orderAmount"]) * 100), "currency": "EGP", "payment": body.get("fawryRefNumber")}
    if gw == "tap":
        if body.get("status") != "CAPTURED":
            return None
        return {"order": (body.get("reference") or {}).get("order"), "minor": round(float(body["amount"]) * 100), "currency": body.get("currency"), "payment": body.get("id")}
    o = body.get("obj") or {}
    if o.get("success") is not True or any(o.get(k) for k in ("pending", "is_voided", "is_refunded", "is_auth", "error_occured")):
        return None
    return {"order": (o.get("order") or {}).get("merchant_order_id"), "minor": o.get("amount_cents"), "currency": o.get("currency"), "payment": o.get("id")}


def gateway_for(country_pack: str) -> str:
    choices = COUNTRY_GATEWAYS.get(country_pack, COUNTRY_GATEWAYS["Egypt"])
    return next((g for g in choices if os.getenv(GATEWAY_KEYS[g], "").strip()), choices[0])


def _open_payment_page(p: dict[str, Any], reference_id: str, name: str, key: str) -> tuple[str, str]:
    """Ask the gateway for its own payment page: (its number, the page's address). Card details never reach us."""
    import requests

    gw, shop = p["gateway"], os.getenv("SHOP_URL", "").strip().rstrip("/")
    api = os.getenv("PUBLIC_API_URL", "").strip().rstrip("/")
    if not shop.startswith("https://") or not api.startswith("https://"):
        raise ValueError("SHOP_URL and PUBLIC_API_URL must be filled in with https addresses.")
    hook = f"{api}/erp/api/method/nexus_pharmacy.api.payment_gateways.payment_webhook?gateway={gw}"
    phone = p.get("phone") or (p.get("metadata") or {}).get("phone") or (p.get("billing_data") or {}).get("phone_number") or "NA"
    if gw == "paymob":
        methods = [int(x) for x in os.getenv("PAYMOB_INTEGRATION_IDS", "").split(",") if x.strip()]
        body = {
            "amount": p["amount_cents"], "currency": p["currency"], "payment_methods": methods, "items": [], "special_reference": reference_id, "notification_url": hook, "redirection_url": shop,
            "billing_data": {"first_name": name, "last_name": name, "phone_number": phone, "email": "NA"},
        }
        got = requests.post("https://accept.paymob.com/v1/intention/", json=body, headers={"Authorization": f"Token {key}"}, timeout=20)
        got.raise_for_status()
        data = got.json()
        return str(data["id"]), f"https://accept.paymob.com/unifiedcheckout/?publicKey={os.getenv('PAYMOB_PUBLIC_KEY', '').strip()}&clientSecret={data['client_secret']}"
    if gw == "moyasar":
        body = {k: p[k] for k in ("amount", "currency", "description", "metadata")} | {"success_url": shop, "back_url": shop}
        got = requests.post("https://api.moyasar.com/v1/invoices", json=body, auth=(key, ""), timeout=20)
        got.raise_for_status()
        return str(got.json()["id"]), got.json()["url"]
    if gw == "tap":
        body = {
            "amount": p["amount"], "currency": p["currency"], "customer": {"first_name": name, "phone": {"country_code": "966", "number": phone[-9:]}},
            "source": {"id": "src_all"}, "reference": {"order": reference_id, "transaction": reference_id}, "redirect": {"url": shop}, "post": {"url": hook},
        }
        got = requests.post("https://api.tap.company/v2/charges", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=20)
        got.raise_for_status()
        return str(got.json()["id"]), got.json()["transaction"]["url"]
    if gw == "fawry":
        merchant, price = os.getenv("FAWRY_MERCHANT_CODE", "").strip(), f"{p['amount']:.2f}"
        body = {
            "merchantCode": merchant, "merchantRefNum": reference_id, "customerMobile": phone, "customerName": name, "language": "ar-eg", "returnUrl": shop, "orderWebHookUrl": hook,
            "chargeItems": [{"itemId": reference_id, "description": "Pharmacy order", "price": float(price), "quantity": 1}],
            "signature": hashlib.sha256(f"{merchant}{reference_id}{shop}{reference_id}1{price}{key}".encode()).hexdigest(),
        }
        base = os.getenv("FAWRY_BASE_URL", "").strip().rstrip("/") or "https://www.atfawry.com"
        got = requests.post(f"{base}/fawrypay-api/api/payments/init", json=body, timeout=20)
        got.raise_for_status()
        return reference_id, got.text.strip().strip('"')
    form = {
        "mode": "payment", "success_url": shop, "cancel_url": shop, "client_reference_id": reference_id, "payment_intent_data[metadata][reference_id]": reference_id,
        "line_items[0][quantity]": 1, "line_items[0][price_data][currency]": p["currency"], "line_items[0][price_data][unit_amount]": p["amount"],
        "line_items[0][price_data][product_data][name]": f"Pharmacy order {reference_id}",
    }
    got = requests.post("https://api.stripe.com/v1/checkout/sessions", data=form, headers={"Authorization": f"Bearer {key}", "Idempotency-Key": reference_id}, timeout=20)
    got.raise_for_status()
    return str(got.json()["id"]), got.json()["url"]


def create_online_payment_intent(
    gateway: str,
    amount: float,
    currency: str,
    reference_id: str,
    customer_phone: str = "",
    customer_name: str = "",
) -> dict[str, Any]:
    """Open the gateway's payment page for an order. For the server's own use: the amount must come from the stored order.

    Without the gateway's key nothing is called and no money is taken; `status` says so. An order counts as paid only
    once the gateway's signed notification arrives (payment_webhook).
    """
    payload = build_payment_intent_payload(gateway, amount, currency, reference_id, customer_phone)
    gw = payload["gateway"]
    key = os.getenv(GATEWAY_KEYS[gw], "").strip()
    if not key:
        return {"status": "sandbox_intent", "intent_id": f"{gw}_{reference_id}", "payload": payload}
    try:
        number, page = _open_payment_page(payload, reference_id, customer_name or "Customer", key)
        if not str(page).startswith("https://"):
            raise ValueError("The gateway gave no payment page.")
    except Exception as exc:  # the order stays, to be paid at the door
        import frappe

        frappe.log_error(title=f"{gw} payment page not opened", message=f"{type(exc).__name__} for {reference_id}")
        return {"status": "failed", "intent_id": "", "payment_url": ""}
    return {"status": "created", "intent_id": number, "payment_url": page}


def payment_webhook(gateway: str) -> dict[str, Any]:
    """Called by the payment gateway. Marks an order as paid when the signature, order, amount and currency all match."""
    import frappe
    from nexus_pharmacy.api.security import flag_for_review, log_audit_event

    gw = (gateway or "").strip().lower()
    raw = frappe.request.get_data(as_text=True)
    signature = frappe.request.headers.get({"stripe": "Stripe-Signature", "tap": "hashstring"}.get(gw, "")) or frappe.request.args.get("hmac")
    # Tap and Fawry sign with the account's own key; the others have a separate one for notifications.
    source = GATEWAY_KEYS[gw] if gw in ("tap", "fawry") else f"{gw.upper()}_WEBHOOK_SECRET"
    secret = os.getenv(source, "").strip() if gw in SUPPORTED_GATEWAYS else ""
    if not verify_gateway_webhook_signature(gw, raw, signature or "", secret):
        frappe.throw("Invalid webhook signature.", frappe.AuthenticationError)
    paid = paid_amount(gw, json.loads(raw))
    if not paid:
        return {"received": True}
    order = str(paid["order"] or "")
    if not order and paid.get("session"):  # a payment made on an invoice page carries the page's number instead
        order = str(frappe.db.get_value("Delivery Order", {"payment_reference": f"{gw}:open:{paid['session']}"}, "name") or "")
    row = frappe.db.get_value(
        "Delivery Order", order, ["name", "company", "delivery_fee", "paid_online", "payment_reference"], as_dict=True, for_update=True
    )
    if not row:
        frappe.log_error(title="Payment for an unknown order", message=f"{gw} payment {paid['payment']}")
        return {"received": True}
    if row["paid_online"]:
        return {"received": True}  # gateways repeat their notifications
    lines = frappe.get_all("Delivery Order Item", filters={"parent": row["name"]}, fields=["qty", "rate"])
    due = round(sum(float(x["qty"] or 0) * float(x["rate"] or 0) for x in lines) + float(row["delivery_fee"] or 0), 2)
    currency = str(frappe.db.get_value("Company", row["company"], "default_currency") or "")
    got = round(float(paid["minor"] or 0) / 100, 2)
    if abs(got - due) > 0.01 or str(paid["currency"] or "").upper() != currency.upper():
        flag_for_review(
            "Cash Difference", str(paid["payment"]), f"Paid online: {got:.2f} {paid['currency']}. The order costs {due:.2f} {currency}.",
            "Delivery Order", row["name"], {"company": row["company"], "gateway": gw, "payment": paid["payment"]},
        )
        return {"received": True}
    frappe.db.set_value("Delivery Order", row["name"], {"paid_online": 1, "payment_reference": f"{gw}:{paid['payment']}"[:140], "cod_amount": 0})
    log_audit_event(
        action="online_payment_received", reference_doctype="Delivery Order", reference_name=row["name"],
        after_data={"gateway": gw, "payment": paid["payment"], "amount": got},
    )
    return {"received": True}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        # The gateway can't sign in; its signature is checked instead.
        payment_webhook = frappe.whitelist(allow_guest=True, methods=["POST"])(payment_webhook)
except ImportError:
    pass
