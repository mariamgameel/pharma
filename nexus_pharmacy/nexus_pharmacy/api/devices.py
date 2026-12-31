"""Which computer is which till. The owner makes a short code in the back office; typed on a till, it is swapped for that till's own key.

All tills reach the back office through one shared account, so without its key a browser that merely opens the till's
page can't read or send anything.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from nexus_pharmacy.api.security import (
    TILL_ACCOUNT_ROLE,
    TILL_CALLERS,
    assert_company_access,
    log_audit_event,
    require_role,
    too_many,
)

OWNER = ("Pharmacy Owner",)
DEVICE = "POS Device Registry"
DEVICE_HEADER = "X-Till-Device"
PAIR_PATH = "/api/method/nexus_pharmacy.api.devices.pair_till"
CODE_LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # nothing that is easily misread
CODE_LENGTH = 8
CODE_MINUTES = 15
# The till looks for these words to offer connecting again: see pos-app/src/lib/tillIdentity.ts.
NOT_CONNECTED = "This till is not connected to the back office. Ask the owner for a new connection code."


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def clean_code(code: str | None) -> str:
    """A code as typed: spaces, dashes and small letters don't matter."""
    return "".join(c for c in str(code or "").upper() if c.isalnum())


def _device_for_owner(device: str) -> dict[str, Any]:
    import frappe

    require_role(OWNER)
    row = frappe.db.get_value(DEVICE, device, ["name", "company", "pos_profile", "active"], as_dict=True)
    if not row:
        frappe.throw(f"Till {device} was not found.")
    assert_company_access(row["company"])
    return dict(row)


def create_pairing_code(device: str) -> dict[str, Any]:
    """A one-time code that connects a computer as this till. A new code replaces the last one."""
    import frappe
    from frappe.utils import now_datetime

    row = _device_for_owner(device)
    if not row["active"]:
        frappe.throw("This till is switched off. Tick Active and save first.")
    if not row["pos_profile"] or frappe.db.get_value("POS Profile", row["pos_profile"], "company") != row["company"]:
        frappe.throw("Choose a POS Profile of this company for the till and save first.")
    code = "".join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
    frappe.db.set_value(DEVICE, row["name"], {"pairing_hash": _digest(code), "pairing_expires": now_datetime() + timedelta(minutes=CODE_MINUTES)})
    log_audit_event(action="till_code_created", reference_doctype=DEVICE, reference_name=row["name"])
    return {"code": f"{code[:4]}-{code[4:]}", "minutes": CODE_MINUTES}


def disconnect_till(device: str) -> dict[str, bool]:
    """For a lost, sold or replaced computer: its key stops working at once."""
    import frappe

    row = _device_for_owner(device)
    frappe.db.set_value(DEVICE, row["name"], {"key_hash": "", "pairing_hash": "", "pairing_expires": None, "paired_at": None})
    log_audit_event(action="till_disconnected", reference_doctype=DEVICE, reference_name=row["name"])
    return {"disconnected": True}


def pair_till(code: str, pos_profile: str | None = None) -> dict[str, str]:
    """Swap a code for the till's own key, which is shown to that till only. Any earlier key of this till stops working.

    `pos_profile` is sent by a till that already holds sales: they must not end up in another branch.
    """
    import frappe
    from frappe.utils import get_datetime, now_datetime

    frappe.only_for(list(TILL_CALLERS))
    row = frappe.db.get_value(
        DEVICE, {"pairing_hash": _digest(clean_code(code)), "active": 1}, ["name", "company", "pos_profile", "pairing_expires"], as_dict=True, for_update=True
    )
    if not row or not row["pairing_expires"] or get_datetime(row["pairing_expires"]) < now_datetime():
        if too_many(f"till_pair:{getattr(frappe.local, 'request_ip', '') or 'unknown'}", 20, 3600):
            frappe.throw("Too many wrong codes. Try again in an hour.")
        frappe.throw("This code is wrong or has expired. Ask for a new one.")
    if pos_profile and pos_profile != row["pos_profile"]:
        frappe.throw(f"This computer still holds the data of {pos_profile}, but the code is for {row['pos_profile']}. Use a code for {pos_profile}.")
    key = secrets.token_urlsafe(32)
    frappe.db.set_value(DEVICE, row["name"], {"key_hash": _digest(key), "pairing_hash": "", "pairing_expires": None, "paired_at": now_datetime()})
    log_audit_event(action="till_connected", reference_doctype=DEVICE, reference_name=row["name"], device_id=row["name"])
    return {"device": row["name"], "key": key, "company": row["company"], "pos_profile": row["pos_profile"]}


def check_till_device() -> None:
    """Runs on every request (auth_hooks). The tills' shared account is of no use without the key of a connected till."""
    import frappe

    user = frappe.session.user
    if user in ("Guest", "Administrator") or TILL_ACCOUNT_ROLE not in frappe.get_roles(user):
        return
    if str(getattr(frappe.local.request, "path", "") or "") == PAIR_PATH:
        return
    key = frappe.get_request_header(DEVICE_HEADER) or ""
    row = key and frappe.db.get_value(DEVICE, {"key_hash": _digest(key), "active": 1}, ["name", "company", "pos_profile"], as_dict=True)
    if not row:
        frappe.throw(NOT_CONNECTED, frappe.PermissionError)
    frappe.local.till_device = dict(row)


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        create_pairing_code = frappe.whitelist(methods=["POST"])(create_pairing_code)
        disconnect_till = frappe.whitelist(methods=["POST"])(disconnect_till)
        pair_till = frappe.whitelist(methods=["POST"])(pair_till)
except ImportError:
    pass
