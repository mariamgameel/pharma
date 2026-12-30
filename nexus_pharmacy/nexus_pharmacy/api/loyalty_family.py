"""Category Loyalty Points (CUS-02), Family Accounts (CUS-03), and Saudi PDPL Strict Health-Marketing Ban (DP-03)."""

from __future__ import annotations

from datetime import date
from typing import Any

DEFAULT_CATEGORY_POINT_RATES: dict[str, float] = {
    "Cosmetics": 2.0,  # 2 points per currency unit
    "OTC": 1.0,
    "Baby Care": 1.5,
    "Pharmaceuticals": 0.5,  # Rx items earn reduced/zero points depending on regulation
}


def calculate_loyalty_points(lines: list[dict[str, Any]], rates: dict[str, float] | None = None) -> dict[str, float]:
    """Compute loyalty points earned across cart lines by item category (CUS-02)."""
    rate_map = rates or DEFAULT_CATEGORY_POINT_RATES
    total_points = 0.0
    for line in lines:
        amount = max(0.0, float(line.get("net_amount", 0)))
        category = str(line.get("category") or "OTC")
        rate = float(rate_map.get(category, 1.0))
        total_points += amount * rate
    return {
        "points_earned": round(total_points, 2),
        "cashback_value": round(total_points * 0.05, 2),  # 100 pts = 5 EGP / SAR
    }


def check_marketing_message_allowed(
    country_pack: str,
    is_health_segment: bool,
    has_marketing_consent: bool,
    has_health_consent: bool,
    message_kind: str = "marketing",  # "marketing" | "refill_reminder" | "transactional"
) -> tuple[bool, str]:
    """Enforce Egypt PDPL (DP-01/02) & Saudi PDPL strict ban on health-based marketing (DP-03)."""
    if message_kind == "transactional":
        return True, "Transactional message allowed."

    if message_kind == "refill_reminder":
        if not has_health_consent:
            return False, "Customer has not granted refill/health reminder consent (DP-02)."
        return True, "Customer-requested refill reminder allowed."

    # Marketing message — normalize all Saudi Arabia aliases (DP-03)
    saudi_aliases = {"saudi arabia", "saudi", "ksa", "sa"}
    if country_pack.strip().lower() in saudi_aliases and is_health_segment:
        return False, "BLOCKED by Saudi PDPL (DP-03): Health-based segments cannot be used for marketing regardless of consent."

    if not has_marketing_consent:
        return False, "Customer has not opted in to marketing messages (CUS-04)."

    if is_health_segment and not has_health_consent:
        return False, "Health-based segment marketing requires explicit health consent (DP-02)."

    return True, "Marketing message allowed."


def points_left(entries: list[dict[str, Any]], today: date) -> float:
    """Points still usable. Spending takes the points that expire first, so expired points that were already
    spent are not taken off again. `entries` are in the order they were posted."""
    lots: list[list[Any]] = []  # [expiry, points]
    owed = 0.0
    for e in entries:
        points = float(e.get("loyalty_points") or 0)
        expiry, posted = e.get("expiry_date") or date.max, e.get("posting_date") or today
        if points > 0:
            used = min(owed, points)
            owed -= used
            lots.append([expiry, points - used])
            continue
        need = -points
        for lot in sorted((x for x in lots if x[0] >= posted), key=lambda x: x[0]):
            take = min(need, lot[1])
            lot[1] -= take
            need -= take
        owed += need
    return round(max(0.0, sum(p for expiry, p in lots if expiry >= today) - owed), 2)


def _unexpired_loyalty_balance(customer: str, company: str | None = None, lock: bool = False) -> float:
    """Points the customer can use now. With lock=True, reads the latest entries and keeps others from adding any."""
    import frappe
    from frappe.utils import getdate

    where, values = "customer = %(customer)s", {"customer": customer, "company": company}
    if company:
        where += " AND company = %(company)s"
    entries = frappe.db.sql(
        f"""SELECT loyalty_points, expiry_date, posting_date FROM `tabLoyalty Point Entry`
        WHERE {where} ORDER BY posting_date, creation{' FOR UPDATE' if lock else ''}""",
        values,
        as_dict=True,
    )
    return points_left(entries, getdate() or date.today())


def _get_customer_loyalty_balance_internal(phone: str, company: str | None = None) -> dict[str, Any]:
    """Internal helper (already authenticated by caller or OTP portal token)."""
    import frappe

    clean = (phone or "").strip()
    if not clean:
        return {"customer": None, "loyalty_points": 0.0, "cashback_value": 0.0, "loyalty_program": None}

    customer = frappe.db.get_value("Customer", {"mobile_no": clean}, ["name", "loyalty_program"], as_dict=True)
    if not customer or not isinstance(customer, dict):
        return {"customer": None, "loyalty_points": 0.0, "cashback_value": 0.0, "loyalty_program": None}

    total = _unexpired_loyalty_balance(customer["name"], company=company)
    return {
        "customer": customer["name"],
        "loyalty_points": total,
        "cashback_value": round(total * 0.05, 2),
        "loyalty_program": customer.get("loyalty_program"),
    }


def get_customer_loyalty_balance(phone: str, company: str | None = None) -> dict[str, Any]:
    """Read a customer's live balance from ERPNext's built-in Loyalty Point Entry ledger (CUS-02)."""
    from nexus_pharmacy.api.security import STAFF_ROLES, require_role, resolve_company

    require_role(STAFF_ROLES)
    return _get_customer_loyalty_balance_internal(phone, company=resolve_company(company))


def reverse_loyalty_points_for_invoice(
    original_invoice: str,
    invoice_name: str,
    returned_share: float,
) -> float:
    """Undo a sale's points when it is returned (`returned_share` of it) or voided (all of it, on the same invoice).

    Takes back exactly what that sale earned and gives back what was spent on it, so buying and returning gains nothing.
    """
    import frappe
    from frappe.utils import add_days, nowdate
    from nexus_pharmacy.api.security import log_audit_event

    sale = frappe.db.get_value("POS Invoice", original_invoice, ["customer", "company"], as_dict=True)
    if not sale or not sale["customer"] or sale["customer"] == "Walk-in Customer":
        return 0.0
    customer = sale["customer"]
    frappe.db.get_value("Customer", customer, "name", for_update=True)
    if invoice_name != original_invoice and frappe.db.exists("Loyalty Point Entry", {"invoice": invoice_name}):
        return 0.0
    entries = frappe.get_all(
        "Loyalty Point Entry", filters={"invoice": original_invoice, "customer": customer}, fields=["loyalty_points", "loyalty_program"]
    )
    net = sum(float(e["loyalty_points"] or 0) for e in entries)
    change = -round(net * min(1.0, max(0.0, float(returned_share))))
    if not change:
        return 0.0
    posting = nowdate()
    frappe.get_doc(
        {
            "doctype": "Loyalty Point Entry",
            "loyalty_program": entries[0]["loyalty_program"],
            "customer": customer,
            "invoice_type": "POS Invoice",
            "invoice": invoice_name,
            "loyalty_points": change,
            "purchase_amount": 0,
            "posting_date": posting,
            "expiry_date": add_days(posting, 365) if change > 0 else posting,
            "company": sale["company"],
        }
    ).insert(ignore_permissions=True)
    log_audit_event(
        action="loyalty_points_reversed",
        reference_doctype="POS Invoice",
        reference_name=invoice_name,
        after_data={"customer": customer, "sale": original_invoice, "points_change": change},
    )
    return float(-change)


def record_loyalty_points_for_sale(
    customer: str,
    company: str,
    invoice_name: str,
    lines: list[dict[str, Any]],
) -> float:
    """Award category-weighted loyalty points into ERPNext's Loyalty Program for a synced POS sale."""
    import frappe
    from frappe.utils import add_days, nowdate

    if not customer or customer == "Walk-in Customer":
        return 0.0
    program = frappe.db.get_value("Customer", customer, "loyalty_program") or frappe.db.get_value(
        "Loyalty Program", {"company": company}, "name"
    )
    if not program or frappe.db.exists("Loyalty Point Entry", {"invoice": invoice_name, "loyalty_points": [">", 0]}):
        return 0.0

    calc = calculate_loyalty_points(lines)
    pts = round(calc["points_earned"])
    if pts <= 0:
        return 0.0

    posting = nowdate()
    frappe.get_doc(
        {
            "doctype": "Loyalty Point Entry",
            "loyalty_program": str(program),
            "customer": customer,
            "invoice_type": "POS Invoice",
            "invoice": invoice_name,
            "loyalty_points": pts,
            "purchase_amount": round(sum(float(l.get("net_amount") or 0) for l in lines), 2),
            "posting_date": posting,
            "expiry_date": add_days(posting, 365),
            "company": company,
        }
    ).insert(ignore_permissions=True)
    return float(pts)


def calculate_loyalty_redemption(
    points_to_redeem: float,
    available_points: float,
    invoice_total: float,
    point_value: float = 0.05,
) -> dict[str, float]:
    """Pure-Python loyalty redemption calculator capping redemption to available points and invoice total (CUS-02)."""
    req_pts = max(0.0, float(points_to_redeem or 0))
    avail = max(0.0, float(available_points or 0))
    max_pts_for_total = max(0.0, float(invoice_total or 0)) / max(0.0001, point_value)
    applied_pts = round(min(req_pts, avail, max_pts_for_total), 2)
    return {
        "points_redeemed": applied_pts,
        "discount_amount": round(applied_pts * point_value, 2),
        "remaining_points": round(max(0.0, avail - applied_pts), 2),
    }


def redeem_loyalty_points_for_sale(
    customer: str,
    company: str,
    invoice_name: str,
    points_to_redeem: float,
    invoice_total: float,
) -> dict[str, float]:
    """Internal helper posting a negative Loyalty Point Entry with row locking and invoice validation (CUS-02)."""
    import frappe
    from frappe.utils import nowdate
    from nexus_pharmacy.api.security import log_audit_event

    if not customer or customer == "Walk-in Customer" or float(points_to_redeem or 0) <= 0:
        return {"points_redeemed": 0.0, "discount_amount": 0.0, "remaining_points": 0.0}

    # Lock customer row to serialize concurrent redemptions (prevents TOCTOU double-spend)
    frappe.db.get_value("Customer", customer, "name", for_update=True)

    # Verify referenced POS Invoice exists, matches customer/company, and hasn't already been redeemed
    inv_meta = frappe.db.get_value("POS Invoice", invoice_name, ["customer", "company", "grand_total", "discount_amount"], as_dict=True)
    if not inv_meta or inv_meta.get("customer") != customer or inv_meta.get("company") != company:
        frappe.throw("Invalid POS Invoice reference for loyalty redemption.")
    if frappe.db.exists("Loyalty Point Entry", {"invoice": invoice_name, "customer": customer, "loyalty_points": ["<", 0]}):
        return {"points_redeemed": 0.0, "discount_amount": 0.0, "remaining_points": _unexpired_loyalty_balance(customer, company)}

    program = frappe.db.get_value("Customer", customer, "loyalty_program") or frappe.db.get_value(
        "Loyalty Program", {"company": company}, "name"
    )
    if not program:
        return {"points_redeemed": 0.0, "discount_amount": 0.0, "remaining_points": 0.0}

    available = _unexpired_loyalty_balance(customer, company=company, lock=True)
    # The invoice total is already less the points' value.
    before_points = float(inv_meta.get("grand_total") or 0) + float(inv_meta.get("discount_amount") or 0)
    verified_total = min(float(invoice_total or 0), before_points)
    calc = calculate_loyalty_redemption(points_to_redeem, available, verified_total)
    if calc["points_redeemed"] <= 0:
        return calc

    posting = nowdate()
    frappe.get_doc(
        {
            "doctype": "Loyalty Point Entry",
            "loyalty_program": str(program),
            "customer": customer,
            "invoice_type": "POS Invoice",
            "invoice": invoice_name,
            "loyalty_points": -round(calc["points_redeemed"]),
            "purchase_amount": round(verified_total, 2),
            "posting_date": posting,
            "expiry_date": posting,
            "company": company,
        }
    ).insert(ignore_permissions=True)
    log_audit_event(
        action="loyalty_points_redeemed",
        reference_doctype="POS Invoice",
        reference_name=invoice_name,
        after_data={"customer": customer, **calc},
    )
    return calc


def get_till_customers(company: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    """Return synced customer directory with loyalty balances and PHI-gated chronic profiles (POS-13, ROLE-03)."""
    import frappe
    from nexus_pharmacy.api.security import PHI_ALLOWED_ROLES, STAFF_ROLES, require_role, resolve_company

    person = require_role(STAFF_ROLES)
    company = resolve_company(company)

    rows = frappe.get_all(
        "Customer",
        filters={"disabled": 0, "is_anonymized": 0},
        fields=[
            "name",
            "customer_name",
            "mobile_no",
            "consent_transactional",
            "consent_refill_reminders",
            "consent_marketing",
            "consent_ai_health_segments",
        ],
        limit=min(500, max(1, int(limit))),
    )
    can_phi = person == "Administrator" or bool(set(frappe.get_roles(person)) & PHI_ALLOWED_ROLES)

    out: list[dict[str, Any]] = []
    for r in rows:
        phone = str(r.get("mobile_no") or "").strip()
        if not phone:
            continue
        pts = _unexpired_loyalty_balance(r["name"], company=company)
        chronic: list[str] = []
        if can_phi:
            cp = frappe.get_all(
                "Customer Chronic Profile",
                filters={"customer": r["name"]},
                fields=["item_code", "refill_interval_days"],
            )
            chronic = [f"{c['item_code']} ({c.get('refill_interval_days') or 30}d)" for c in cp]
        out.append(
            {
                "id": r["name"],
                "name": str(r.get("customer_name") or r["name"]),
                "phone": phone,
                "loyaltyPoints": round(max(0.0, pts), 2),
                "chronicMeds": chronic,
                "consents": {
                    "transactional": bool(r.get("consent_transactional")),
                    "refill_reminders": bool(r.get("consent_refill_reminders")),
                    "marketing": bool(r.get("consent_marketing")),
                    "ai_health_segments": bool(r.get("consent_ai_health_segments")),
                },
            }
        )
    return out


def list_family_members(customer_or_phone: str) -> list[dict[str, Any]]:
    """Return family members linked under a household customer account (CUS-03)."""
    import frappe
    from nexus_pharmacy.api.security import PHI_ALLOWED_ROLES, log_audit_event, mask_sensitive_value, require_role

    require_role(PHI_ALLOWED_ROLES)
    cust = (
        customer_or_phone
        if frappe.db.exists("Customer", customer_or_phone)
        else frappe.db.get_value("Customer", {"mobile_no": customer_or_phone}, "name")
    )
    if not cust:
        return []
    rows = frappe.get_all(
        "Customer Family Member",
        filters={"parent": str(cust), "parenttype": "Customer"},
        fields=["name", "member_name", "relationship", "birth_year", "national_id_optional"],
        order_by="idx asc",
    )
    log_audit_event(action="family_members_viewed", reference_doctype="Customer", reference_name=str(cust))
    for r in rows:
        if r.get("national_id_optional"):
            r["national_id_optional"] = mask_sensitive_value(str(r["national_id_optional"]))
    return rows


def add_family_member(
    customer_or_phone: str,
    member_name: str,
    relationship: str = "Dependent",
    birth_year: int | str | None = None,
) -> dict[str, Any]:
    """Attach a family member to a household Customer profile (CUS-03)."""
    import frappe
    from nexus_pharmacy.api.security import PHI_ALLOWED_ROLES, log_audit_event, require_role

    require_role(PHI_ALLOWED_ROLES)
    if not (member_name or "").strip():
        frappe.throw("The family member's name is required.")
    cust_name = (
        customer_or_phone
        if frappe.db.exists("Customer", customer_or_phone)
        else frappe.db.get_value("Customer", {"mobile_no": customer_or_phone}, "name")
    )
    if not cust_name:
        frappe.throw("Customer not found.")
    doc = frappe.get_doc("Customer", str(cust_name))
    doc.append(
        "family_members",
        {"member_name": member_name.strip(), "relationship": relationship, "birth_year": int(birth_year) if birth_year else None},
    )
    doc.save(ignore_permissions=True)
    log_audit_event(action="family_member_added", reference_doctype="Customer", reference_name=str(cust_name))
    return {"customer": doc.name, "member_name": member_name.strip(), "relationship": relationship}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_customer_loyalty_balance = frappe.whitelist(methods=["POST"])(get_customer_loyalty_balance)
        get_till_customers = frappe.whitelist(methods=["POST"])(get_till_customers)
        list_family_members = frappe.whitelist(methods=["POST"])(list_family_members)
        add_family_member = frappe.whitelist(methods=["POST"])(add_family_member)
except ImportError:
    pass
