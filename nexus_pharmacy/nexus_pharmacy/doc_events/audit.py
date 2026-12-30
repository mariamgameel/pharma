"""Immutability guards for Audit Logs, Posted Tax Docs, Rx, and Controlled Drug Registers (NFR-09, DP-05)."""

from __future__ import annotations


def prevent_audit_log_delete(doc, method=None):
    import frappe

    frappe.throw("Pharmacy Audit Logs are append-only and cannot be deleted.")


def prevent_audit_log_modify(doc, method=None):
    import frappe

    if not doc.is_new():
        frappe.throw("Pharmacy Audit Logs are immutable and cannot be modified after creation.")


def prevent_posted_tax_doc_delete(doc, method=None):
    import frappe

    if doc.docstatus != 0 or doc.get("tax_authority_uuid"):  # a cancelled one is part of the record too
        frappe.throw("Submitted, cancelled or tax-reported invoices/receipts cannot be deleted (legal retention rule).")


def prevent_legal_record_delete(doc, method=None):
    import frappe

    frappe.throw(f"{doc.doctype} records must be retained for the legal retention period and cannot be deleted.")


def prevent_register_modify(doc, method=None):
    import frappe

    if not doc.is_new():
        frappe.throw("Controlled Drug Register entries can't be changed. Correct a mistake with a new stock movement.")


def protect_register_origin(doc, method=None):
    """Lines come from sales, purchases and stock entries only; one typed by hand would break the running balance."""
    import frappe

    if not doc.get("voucher_no") or not frappe.db.exists(str(doc.get("voucher_type")), str(doc.get("voucher_no"))):
        frappe.throw("The Controlled Drug Register is filled in by sales, purchases and stock movements, not by hand.")


# Fields that say nothing about what a person changed, or must never be written into a log
UNLOGGED = {"modified", "modified_by", "last_active", "last_login", "last_ip", "last_known_versions", "login_after", "api_secret", "new_password", "pos_pin_hash", "reset_password_key",
            "last_reset_password_key_generated_on", "client_secret", "pharmacy_notes", "national_id_optional", "insurance_member_card_no"}


def changed_fields(before: dict, after: dict) -> tuple[dict, dict]:
    """Old and new value of each plain field that differs. For a private field only that it changed."""
    old, new = {}, {}
    for key in sorted(set(before) | set(after)):
        a, b = before.get(key), after.get(key)
        if key.startswith("_") or isinstance(a, (list, dict)) or isinstance(b, (list, dict)) or str(a if a is not None else "") == str(b if b is not None else ""):
            continue
        if key in UNLOGGED:
            if key in ("pos_pin_hash", "new_password", "pharmacy_notes", "national_id_optional", "insurance_member_card_no"):
                old[key], new[key] = "(hidden)", "(changed)"
            continue
        old[key], new[key] = str(a or "")[:300], str(b or "")[:300]
    return old, new


def log_master_change(doc, method=None):
    """on_update of items, prices, people, roles, companies, suppliers, customers and settings: who changed what (NFR-09)."""
    import frappe
    from nexus_pharmacy.api.security import log_audit_event

    if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
        return
    before = doc.get_doc_before_save()
    if before is None:
        log_audit_event(action="record_created", reference_doctype=doc.doctype, reference_name=doc.name)
        return
    old, new = changed_fields(before.as_dict(), doc.as_dict())
    if new:
        log_audit_event(action="record_changed", reference_doctype=doc.doctype, reference_name=doc.name, before_data=old, after_data=new)


def log_master_delete(doc, method=None):
    from nexus_pharmacy.api.security import log_audit_event

    log_audit_event(action="record_deleted", reference_doctype=doc.doctype, reference_name=doc.name)
