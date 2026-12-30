"""Omnichannel Delivery Queue (DEL-01..04) & WhatsApp Guided Ordering Bot with Zero-Medical-Advice Guard (APP-04)."""

from __future__ import annotations

import json
import math
import re
from typing import Any

DELIVERY_FEE_ITEM = "DELIVERY-FEE"
TILL_STATUSES = {"Rx Review", "Confirmed", "Out for Delivery", "Delivered", "Cancelled"}
CLOSED_STATUSES = ("Delivered", "Cancelled")
OLD_SETTLED_TAG = "[COD_SETTLED]"

MEDICAL_ADVICE_PATTERNS = re.compile(
    r"(what should i take|should i take|what dose|\bdosage\b|recommend a medicine|dosage for|can i take|cure for|\bdiagnos\w*|علاج ل|أخد إيه|اخد ايه|جرعة|بديل طبي|تنصحني بدواء|أفضل مضاد حيوي|افضل مضاد حيوي)",
    re.IGNORECASE,
)


def route_order_to_nearest_branch(
    required_items: dict[str, float],
    branches: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Pick the closest branch (lowest distance_km) that holds enough stock for every ordered item (DEL-04)."""
    eligible = []
    for branch in branches:
        stock = branch.get("stock", {})
        if all(float(stock.get(code, 0)) >= qty for code, qty in required_items.items()):
            eligible.append(branch)
    if not eligible:
        return None
    eligible.sort(key=lambda b: float(b.get("distance_km", 9999)))
    return eligible[0]


def verify_order_can_confirm(order: dict[str, Any]) -> tuple[bool, str]:
    """Enforce DEL-02: Any order containing Rx items or an uploaded prescription MUST be approved by a Pharmacist first."""
    has_rx = bool(order.get("has_rx_items") or order.get("prescription_attachment"))
    if has_rx and not order.get("pharmacist_verified_by"):
        return False, "Pharmacist review of the uploaded prescription is required before confirming this order."
    return True, "Ready to dispatch"


def handle_whatsapp_bot_message(message_text: str, has_media_attachment: bool = False) -> dict[str, Any]:
    """Guided WhatsApp ordering bot (APP-04): collects items or Rx photos and hands off to pharmacist; never gives medical advice."""
    text = (message_text or "").strip()
    if MEDICAL_ADVICE_PATTERNS.search(text):
        return {
            "action": "handoff_pharmacist",
            "reply_en": "I cannot give medical advice or recommend dosages. A licensed pharmacist will review your message shortly.",
            "reply_ar": "لا يمكنني تقديم استشارات طبية أو تحديد جرعات. سيتواصل معك صيدلي مرخص حالاً لمساعدتك.",
            "requires_pharmacist": True,
        }

    if has_media_attachment:
        return {
            "action": "rx_uploaded_queue",
            "reply_en": "Thank you! Your prescription image has been queued for our pharmacist to verify before confirming your order.",
            "reply_ar": "شكراً لك! تم استلام صورة الروشتة وتحويلها للصيدلي لمراجعتها قبل تأكيد الطلب.",
            "requires_pharmacist": True,
        }

    return {
        "action": "collect_otc_or_rx",
        "reply_en": "Welcome to Nexus Pharmacy! Send the OTC item names you need or upload a photo of your prescription, plus your delivery address.",
        "reply_ar": "أهلاً بك في صيدلية نيكسس! أرسل أسماء المنتجات المطلوبة أو صورة الروشتة مع عنوان التوصيل.",
        "requires_pharmacist": False,
    }



def edit_outcome(server: dict | None, sent: dict) -> str:
    """What to do with an order from a till: "apply" it, "keep" the server's newer copy, or nothing as they agree ("same").

    Two tills and the back office can change one order. A delivery is final: money was taken for it.
    """
    if server is None:
        return "apply"
    if server["status"] == sent.get("status") and server["status"] in CLOSED_STATUSES:
        return "same"
    if server["status"] == "Delivered":
        return "keep"
    if sent.get("status") == "Delivered" or sent.get("version") == server["version"]:
        return "apply"
    return "keep"


def _save_till_order(o: dict, company: str, warehouse: str) -> str:
    import frappe
    from frappe.utils import convert_utc_to_system_timezone, get_datetime
    from nexus_pharmacy.api.pos import normalize_sale_time, resolve_till_customer
    from nexus_pharmacy.api.prescriptions import resolve_prescription
    from nexus_pharmacy.api.security import assert_valid_pin_approval, flag_unproven, log_audit_event, till_approval

    if not o.get("id") or o.get("status") not in TILL_STATUSES:
        frappe.throw("Unknown delivery order or status.")

    def local_time(value):
        utc = normalize_sale_time(value)
        return convert_utc_to_system_timezone(get_datetime(utc.rstrip("Z"))).replace(tzinfo=None) if utc else None

    name = frappe.db.get_value("Delivery Order", {"till_order_id": o["id"]}, "name") or (
        o["id"] if frappe.db.exists("Delivery Order", o["id"]) else None
    )
    doc: Any = frappe.get_doc("Delivery Order", str(name), for_update=True) if name else None
    if doc and doc.company != company:
        frappe.throw("This order belongs to another company.")
    outcome = edit_outcome({"status": doc.status, "version": str(doc.modified)} if doc else None, o)
    if outcome != "apply":
        return "ok" if outcome == "same" else "changed_elsewhere"

    invoice = None
    if o["status"] == "Delivered":
        invoice = frappe.db.get_value("POS Invoice", {"offline_client_id": o.get("sale_id"), "docstatus": 1, "company": company}, "name")
        if not o.get("sale_id") or not invoice:
            return "waiting"  # its sale has not arrived yet
    if doc is None:
        doc = frappe.new_doc("Delivery Order")
        doc.update(
            {
                "till_order_id": o["id"], "company": company, "branch_warehouse": warehouse, "channel": o.get("channel"),
                "customer": resolve_till_customer(o.get("customer"), o.get("phone")),
            }
        )
    verified_by = o.get("rx_verified_by") or None
    prescription = resolve_prescription(o.get("prescription"))
    lines = o.get("items") or []
    approved = {"type": "delivery", "id": o["id"], "prescription": o.get("prescription"), "items": [[i.get("item_code"), i.get("qty")] for i in lines]}
    # An approval covers one prescription and these quantities; changing either needs a new one.
    contents = lambda rows: sorted((r.get("item_code"), round(float(r.get("qty") or 0), 3)) for r in rows)
    same = (
        verified_by == doc.get("pharmacist_verified_by")
        and prescription == doc.get("prescription")
        and contents(lines) == contents([r.as_dict() for r in doc.get("items") or []])
    )
    require_rx_proof = bool(verified_by and not same and (doc.get("has_rx_items") or doc.get("prescription_attachment") or prescription))
    with till_approval(verified_by, o.get("approval"), approved, require_proof=require_rx_proof) as approval:
        if verified_by and not same:
            assert_valid_pin_approval(verified_by, "delivery_prescription")
    doc.update(
        {
            "contact_phone": o.get("phone"), "delivery_address": o.get("address"), "customer_note": o.get("note"),
            "branch_warehouse": warehouse, "status": o["status"], "pharmacist_verified_by": verified_by,
            "prescription": prescription, "driver": o.get("driver") or None,
            "delivery_fee": float(o.get("delivery_fee") or 0), "cod_amount": 0 if doc.get("paid_online") else max(0.0, float(o.get("cod_amount") or 0)),
            "cancel_reason": o.get("cancel_reason"), "received_by": o.get("received_by"),
            "dispatched_at": local_time(o.get("dispatched_at")), "delivered_at": local_time(o.get("delivered_at")),
            "pos_invoice": invoice,
        }
    )
    doc.set("items", [{k: line.get(k) for k in ("item_code", "qty", "batch_no", "rate")} for line in lines])
    doc.save(ignore_permissions=True)
    flag_unproven(approval, o["id"], "Delivery Order", doc.name or "", o)
    log_audit_event(
        action="delivery_order_updated", reference_doctype="Delivery Order", reference_name=doc.name or "",
        after_data={"status": doc.status, "driver": doc.driver, "pharmacist": verified_by, "pos_invoice": invoice},
    )
    return "ok"


def sync_delivery_orders(payload_json: str | dict) -> dict:
    """Take the till's order changes, then return the branch's open orders from every channel (DEL-01, DEL-03).

    `known` lists orders the till still shows as open, so it learns when one was closed elsewhere.
    """
    import frappe
    from nexus_pharmacy.api.security import TILL_CALLERS, assert_company_access, assert_pos_profile

    frappe.only_for(list(TILL_CALLERS))
    p = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
    assert_company_access(p.get("company"))
    warehouse = assert_pos_profile(p.get("pos_profile"), p["company"])

    results = []
    for o in p.get("orders") or []:
        frappe.db.savepoint("delivery_order")
        try:
            results.append({"id": o.get("id"), "result": _save_till_order(o, p["company"], warehouse)})
        except frappe.ValidationError as e:
            frappe.db.rollback(save_point="delivery_order")
            results.append({"id": o.get("id"), "result": "refused", "reason": re.sub(r"<[^>]+>", "", str(e))[:200]})
    frappe.clear_messages()

    ids = [o.get("id") for o in p.get("orders") or []] + list(p.get("known") or []) or [""]
    names = set(
        frappe.get_all(
            "Delivery Order",
            filters={"status": ["not in", CLOSED_STATUSES], "company": p["company"]},
            or_filters=[["branch_warehouse", "=", warehouse], ["branch_warehouse", "is", "not set"]],
            pluck="name",
        )
        + frappe.get_all(
            "Delivery Order",
            filters={"company": p["company"]},
            or_filters=[["name", "in", ids], ["till_order_id", "in", ids]],
            pluck="name",
        )
    )
    orders = []
    for name in sorted(names):
        d: Any = frappe.get_doc("Delivery Order", name)
        orders.append(
            {
                "id": d.till_order_id or d.name, "name": d.name, "version": str(d.modified), "created": str(d.creation),
                "channel": d.channel, "customer": frappe.db.get_value("Customer", d.customer, "customer_name"),
                "phone": d.contact_phone or frappe.db.get_value("Customer", d.customer, "mobile_no") or "",
                "address": d.delivery_address, "note": d.customer_note or "", "status": d.status,
                "has_rx": bool(d.has_rx_items or d.prescription_attachment), "has_scan": bool(d.prescription_attachment),
                "prescription": (d.prescription and frappe.db.get_value("Prescription", d.prescription, "till_prescription_id")) or d.prescription,
                "rx_verified_by": d.pharmacist_verified_by, "driver": d.driver, "delivery_fee": float(d.delivery_fee or 0),
                "cancel_reason": d.cancel_reason, "received_by": d.received_by, "paid_online": bool(d.get("paid_online")),
                "items": [
                    {
                        "item_code": r.item_code, "qty": float(r.qty), "batch_no": r.batch_no, "rate": float(r.rate or 0),
                        "expiry": str(frappe.db.get_value("Batch", r.batch_no, "expiry_date")) if r.batch_no else None,
                    }
                    for r in d.items
                ],
            }
        )
    driver_ids = frappe.get_all("Has Role", {"role": "Delivery Driver", "parenttype": "User"}, pluck="parent")
    drivers = frappe.get_all("User", {"name": ["in", driver_ids or [""]], "enabled": 1}, ["name", "full_name"], order_by="full_name")
    vat = frappe.db.sql(
        """
        SELECT COALESCE(SUM(d.tax_rate), 0) FROM `tabItem Tax` it
        JOIN `tabItem Tax Template Detail` d ON d.parent = it.item_tax_template
        WHERE it.parenttype = 'Item' AND it.idx = 1 AND it.parent = %s
        """,
        (DELIVERY_FEE_ITEM,),
    )[0][0]
    raw_fee = frappe.db.get_value("Warehouse", warehouse, "delivery_fee")
    return {
        "results": results,
        "orders": orders,
        "settings": {
            "drivers": drivers,
            "fee": float(str(raw_fee or 0)),
            "fee_vat_rate": float(vat) / 100,
        },
    }


def get_driver_cod_settlement(company: str, driver: str | None = None) -> dict[str, Any]:
    """Summarize unsettled delivered COD orders and cash held per driver for end-of-shift settlement (DEL-03)."""
    import frappe
    from nexus_pharmacy.api.security import ACCOUNTING_ROLES, assert_company_access, require_role

    require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    filters: dict[str, Any] = {"company": company, "status": ["in", ["Out for Delivery", "Delivered"]], "cod_settled": 0}
    if driver:
        filters["driver"] = driver
    rows = frappe.get_all(
        "Delivery Order",
        filters=filters,
        fields=["name", "driver", "status", "cod_amount", "delivery_fee", "delivered_at", "customer", "contact_phone", "customer_note"],
        order_by="modified desc",
    )
    by_driver: dict[str, dict[str, Any]] = {}
    for r in rows:
        if OLD_SETTLED_TAG in str(r.get("customer_note") or ""):
            continue  # handed in before there was a field for it
        drv = str(r.get("driver") or "Unassigned")
        entry = by_driver.setdefault(
            drv, {"driver": drv, "out_for_delivery": 0, "delivered": 0, "cod_cash_held": 0.0, "orders": []}
        )
        if r.get("status") == "Delivered":
            entry["delivered"] += 1
            entry["cod_cash_held"] = round(entry["cod_cash_held"] + float(r.get("cod_amount") or 0), 2)
        else:
            entry["out_for_delivery"] += 1
        entry["orders"].append(r)
    return {"company": company, "drivers": list(by_driver.values())}


def settle_driver_cod(company: str, driver: str, cash_handed_in: float) -> dict[str, Any]:
    """Record a driver's end-of-shift COD cash handover, mark orders settled, and audit log variance (DEL-03)."""
    import frappe
    from frappe.utils import now_datetime
    from nexus_pharmacy.api.security import ACCOUNTING_ROLES, assert_company_access, flag_for_review, log_audit_event, require_role

    receiver = require_role(ACCOUNTING_ROLES)
    assert_company_access(company)
    if not driver:
        frappe.throw("Choose the driver who hands in the cash.")
    if receiver == driver:
        frappe.throw("Somebody else has to receive the cash you hand in.")
    if not math.isfinite(float(cash_handed_in)) or float(cash_handed_in) < 0:
        frappe.throw("cash_handed_in must be non-negative.")
    # Locked, so the same orders can't be settled twice at the same moment.
    orders = frappe.db.sql(
        """SELECT name, cod_amount FROM `tabDelivery Order`
        WHERE company = %s AND driver = %s AND status = 'Delivered' AND COALESCE(cod_settled, 0) = 0
          AND COALESCE(customer_note, '') NOT LIKE %s FOR UPDATE""",
        (company, driver, f"%{OLD_SETTLED_TAG}%"),
        as_dict=True,
    )
    if not orders:
        frappe.throw(f"{driver} has no cash left to hand in.")
    expected = round(sum(float(o["cod_amount"] or 0) for o in orders), 2)
    settled_orders = [o["name"] for o in orders]
    for name in settled_orders:
        frappe.db.set_value("Delivery Order", name, {"cod_settled": 1, "cod_settled_at": now_datetime(), "cod_settled_by": receiver})
    variance = round(float(cash_handed_in) - expected, 2)
    if abs(variance) > 0.05:
        flag_for_review(
            "Cash Difference", settled_orders[0], f"{driver} handed in {float(cash_handed_in):.2f}; {expected:.2f} was collected.",
            "Delivery Order", settled_orders[0], {"company": company, "driver": driver, "orders": settled_orders},
        )
    log_audit_event(
        action="driver_cod_settled",
        reference_doctype="User",
        reference_name=driver,
        after_data={
            "company": company,
            "expected_cod": expected,
            "cash_handed_in": float(cash_handed_in),
            "variance": variance,
            "settled_orders": settled_orders,
        },
    )
    return {
        "driver": driver,
        "expected_cod": expected,
        "cash_handed_in": float(cash_handed_in),
        "variance": variance,
        "settled_count": len(settled_orders),
    }


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        sync_delivery_orders = frappe.whitelist(methods=["POST"])(sync_delivery_orders)
        get_driver_cod_settlement = frappe.whitelist(methods=["POST"])(get_driver_cod_settlement)
        settle_driver_cod = frappe.whitelist(methods=["POST"])(settle_driver_cod)
except ImportError:
    pass
