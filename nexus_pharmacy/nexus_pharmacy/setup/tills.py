"""The account the tills' web server uses to reach the back office. Needed by every pharmacy, not only the demo. Run by setup-tills.sh."""

from nexus_pharmacy.api.security import TILL_ACCOUNT_ROLE

SYNC_USER = "till-sync@pharmacy.eg"


def create_sync_token() -> str:
    """New key for the tills' web server, as key:secret. Replaces any earlier one."""
    import frappe

    if not frappe.db.exists("Role", TILL_ACCOUNT_ROLE):
        frappe.get_doc({"doctype": "Role", "role_name": TILL_ACCOUNT_ROLE, "desk_access": 0}).insert(ignore_permissions=True)
    # It has no password, only an API key. Sales Manager is the ERPNext role that may open and close point-of-sale sessions.
    if frappe.db.exists("User", SYNC_USER):
        user = frappe.get_doc("User", SYNC_USER)
    else:
        user = frappe.get_doc({"doctype": "User", "email": SYNC_USER, "first_name": "Till sync", "send_welcome_email": 0})
        user.insert(ignore_permissions=True)
    user.set("roles", [{"role": r} for r in (TILL_ACCOUNT_ROLE, "Sales Manager", "Sales User", "Accounts User", "Stock User")])
    secret = frappe.generate_hash(length=32)
    user.api_key = user.api_key or frappe.generate_hash(length=15)
    user.api_secret = secret
    user.save(ignore_permissions=True)
    frappe.db.commit()
    return f"{user.api_key}:{secret}"
