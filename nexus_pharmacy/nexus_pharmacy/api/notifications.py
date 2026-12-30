"""Per-Role In-App Notification Engine (NOT-01)."""

from __future__ import annotations

from html import escape, unescape
from typing import Any

OFFICE_ROLES = ("Pharmacy Inventory Manager", "Pharmacy Accountant", "Insurance Officer")

ROLE_NOTIFICATION_RULES: dict[str, list[str]] = {
    "eta_submission_failed": ["Pharmacy Owner", "Branch Manager", "Pharmacy Accountant"],
    "quarantine_return_pending": ["Pharmacist", "Branch Manager"],
    "near_expiry_alert": ["Pharmacy Owner", "Branch Manager", "Pharmacy Inventory Manager"],
    "cold_chain_excursion": ["Pharmacist", "Branch Manager", "Pharmacy Owner"],
    "low_stock_alert": ["Pharmacy Inventory Manager", "Branch Manager"],
    "sync_conflict_alert": ["Pharmacy Owner", "Branch Manager"],
    "breach_deadline_warning": ["Pharmacy Owner", "System Manager"],
}


def get_target_roles_for_event(event_type: str) -> list[str]:
    return ROLE_NOTIFICATION_RULES.get(event_type, ["Pharmacy Owner"])


def send_role_notification(
    event_type: str,
    subject: str,
    message: str,
    reference_doctype: str = "",
    reference_name: str = "",
    company: str | None = None,
) -> dict[str, Any]:
    """Dispatch Frappe Notification Log entries to all active users matching the event's target roles (NOT-01).

    With a company, only people who may see that company. Not callable from outside: the text is shown to managers.
    """
    import frappe
    from nexus_pharmacy.api.security import permitted_companies

    subject, message = escape(subject or "")[:500], escape(message or "")

    roles = get_target_roles_for_event(event_type)
    users = frappe.get_all(
        "Has Role",
        filters={"role": ["in", roles], "parenttype": "User"},
        pluck="parent",
    )
    unique_users = sorted(set(str(u) for u in users if u not in ("Administrator", "Guest")))

    sent = 0
    for user in unique_users:
        if not frappe.db.get_value("User", user, "enabled"):
            continue
        allowed = permitted_companies(user) if company else None
        if allowed is not None and company not in allowed:
            continue
        doc = frappe.get_doc(
            {
                "doctype": "Notification Log",
                "for_user": user,
                "type": "Alert",
                "subject": subject,
                "email_content": message,
                "document_type": reference_doctype or None,
                "document_name": reference_name or None,
            }
        )
        doc.insert(ignore_permissions=True)
        sent += 1
    return {"event_type": event_type, "roles": roles, "notified_users": sent}


def get_user_notifications(limit: int = 20) -> list[dict[str, Any]]:
    """Fetch recent in-app Notification Log alerts for the signed-in user (NOT-01)."""
    import frappe
    from nexus_pharmacy.api.security import STAFF_ROLES, require_role

    rows = frappe.get_all(
        "Notification Log",
        filters={"for_user": require_role(STAFF_ROLES + OFFICE_ROLES)},
        fields=["name", "subject", "email_content", "document_type", "document_name", "read", "creation"],
        order_by="creation desc",
        limit=min(50, max(1, int(limit))),
    )
    # Stored escaped for the back office, which shows HTML; the till shows plain text.
    return [{**r, "subject": unescape(r["subject"] or ""), "email_content": unescape(r["email_content"] or "")} for r in rows]


def mark_notification_read(name: str) -> dict[str, Any]:
    """Mark a single Notification Log alert as read (NOT-01)."""
    import frappe
    from nexus_pharmacy.api.security import STAFF_ROLES, require_role

    if frappe.db.exists("Notification Log", {"name": name, "for_user": require_role(STAFF_ROLES + OFFICE_ROLES)}):
        frappe.db.set_value("Notification Log", name, "read", 1)
        return {"name": name, "read": True}
    return {"name": name, "read": False}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_user_notifications = frappe.whitelist(methods=["POST"])(get_user_notifications)
        mark_notification_read = frappe.whitelist(methods=["POST"])(mark_notification_read)
except ImportError:
    pass
