"""Prescriptions recorded at the till (RX-01), found from the till with a PIN (ROLE-03), and dispensed quantities (RX-07)."""

from __future__ import annotations

import base64
import binascii
import json
from datetime import date
from typing import Any

from nexus_pharmacy.api.security import log_audit_event, verify_second_user_pin

DEFAULT_RX_VALID_DAYS = 90
MAX_SCAN_BYTES = 6 * 1024 * 1024
SCAN_TYPES = {"image/jpeg": ("jpg", b"\xff\xd8\xff"), "image/png": ("png", b"\x89PNG"), "application/pdf": ("pdf", b"%PDF-")}


def decode_scan(data_url: str) -> tuple[bytes, str]:
    """Content and extension of a scan sent as a data URL. The content must really be what it claims to be."""
    head, _, body = (data_url or "").partition(",")
    mime = head.removeprefix("data:").split(";")[0]
    if mime not in SCAN_TYPES or not head.endswith(";base64"):
        raise ValueError("The prescription scan must be a JPG, PNG or PDF.")
    if len(body) > MAX_SCAN_BYTES * 4 // 3 + 4:
        raise ValueError("The prescription scan is too large.")
    try:
        content = base64.b64decode(body, validate=True)
    except binascii.Error as exc:
        raise ValueError("The prescription scan is damaged.") from exc
    extension, magic = SCAN_TYPES[mime]
    if not content.startswith(magic):
        raise ValueError("The prescription scan must be a JPG, PNG or PDF.")
    return content, extension


def allocate_dispensed(lines: list[dict], item_code: str, generic: str | None, qty: float) -> list[dict]:
    """Spread a sold (or, if negative, returned) quantity over prescription lines: the same item first, then the same generic."""
    ordered = [r for r in lines if r["item_code"] == item_code]
    if generic:
        ordered += [r for r in lines if r["item_code"] != item_code and r.get("generic") == generic]
    left = float(qty)
    for row in ordered:
        done = float(row.get("dispensed_qty") or 0)
        room = max(0.0, float(row["qty"]) - done)
        move = min(left, room) if left > 0 else max(left, -done)
        row["dispensed_qty"] = round(done + move, 4)
        left -= move
        if abs(left) < 0.0001:
            return lines
    # Already sold: keep a truthful count even beyond what was prescribed.
    if left > 0 and ordered:
        ordered[0]["dispensed_qty"] = round(float(ordered[0]["dispensed_qty"]) + left, 4)
    return lines


def fill_status(lines: list[dict]) -> str:
    if all(float(r.get("dispensed_qty") or 0) >= float(r["qty"]) - 0.0001 for r in lines):
        return "Filled"
    return "Partially Filled" if any(float(r.get("dispensed_qty") or 0) > 0 for r in lines) else "New"


def resolve_prescription(reference: str | None) -> str | None:
    """Back-office name for a reference that may be the number given at the till."""
    import frappe

    if not reference:
        return None
    found = frappe.db.get_value("Prescription", {"till_prescription_id": reference}, "name")
    return str(found) if found else reference


def prescription_problems(
    lines: list[dict], sold: list[dict], *, prescribed_on: date | None, sold_on: date, valid_days: int, same_patient: bool, open_: bool
) -> list[str]:
    """Why a prescription doesn't allow this sale. `sold` holds only the medicines that need one."""
    problems = []
    if not open_:
        problems.append("The prescription was cancelled.")
    if not same_patient:
        problems.append("The prescription belongs to another patient.")
    if prescribed_on and prescribed_on > sold_on:
        problems.append("The prescription is dated after the sale.")
    if prescribed_on and (sold_on - prescribed_on).days > valid_days:
        problems.append(f"The prescription is older than {valid_days} days.")
    left = [{**r, "room": max(0.0, float(r["qty"]) - float(r.get("dispensed_qty") or 0))} for r in lines]
    for s in sold:
        matches = [r for r in left if r["item_code"] == s["item_code"]]
        if s.get("generic"):
            matches += [r for r in left if r["item_code"] != s["item_code"] and r.get("generic") == s["generic"]]
        if not matches:
            problems.append(f"{s['item_code']} is not on the prescription.")
            continue
        need = float(s["qty"])
        for r in matches:
            take = min(need, r["room"])
            r["room"] -= take
            need -= take
        if need > 0.0001:
            problems.append(f"{s['item_code']}: {need:g} more than what is left on the prescription.")
    return problems


def _generic_of(code: str) -> str | None:
    import frappe

    val = frappe.db.get_value("Item", code, "generic_scientific_name")
    return str(val) if val else None


def check_prescription(doc, rx_rows: list, sold_on: date) -> list[str]:
    """Problems with the prescription behind a POS invoice. Locks it, so two sales can't both use what is left."""
    import frappe
    from frappe.utils import getdate

    if not frappe.db.exists("Prescription", doc.prescription):
        frappe.throw(f"Prescription {doc.prescription} was not found.")
    rx: Any = frappe.get_doc("Prescription", doc.prescription, for_update=True)
    if rx.company != doc.company:
        frappe.throw(f"Prescription {doc.prescription} was not found.")  # another pharmacy's: say no more than that
    days = frappe.db.get_value("Company", doc.company, "prescription_valid_days")
    return prescription_problems(
        [{"item_code": r.item_code, "generic": _generic_of(r.item_code), "qty": r.qty, "dispensed_qty": r.dispensed_qty} for r in rx.items],
        [{"item_code": r.item_code, "generic": _generic_of(r.item_code), "qty": float(r.stock_qty or r.qty or 0)} for r in rx_rows],
        prescribed_on=getdate(rx.prescription_date) if rx.prescription_date else None,
        sold_on=sold_on,
        valid_days=int(str(days or 0)) or DEFAULT_RX_VALID_DAYS,
        same_patient=rx.patient == doc.customer,
        open_=rx.status != "Cancelled",
    )


def record_dispensed(doc, undo: bool = False) -> None:
    """Update the prescription when a POS invoice for it is submitted, or put the quantity back when it is cancelled."""
    import frappe

    if not doc.prescription:
        return
    rx: Any = frappe.get_doc("Prescription", doc.prescription, for_update=True)
    lines = [
        {"item_code": r.item_code, "generic": _generic_of(r.item_code), "qty": r.qty, "dispensed_qty": r.dispensed_qty or 0}
        for r in rx.items
    ]
    for sold in doc.items:
        qty = float(sold.stock_qty or sold.qty)
        allocate_dispensed(lines, sold.item_code, _generic_of(sold.item_code), -qty if undo else qty)
    for row, line in zip(rx.items, lines):
        frappe.db.set_value(row.doctype, row.name, "dispensed_qty", line["dispensed_qty"], update_modified=False)
    frappe.db.set_value("Prescription", rx.name, "status", fill_status(lines))


def sync_prescription(payload_json: str | dict) -> dict:
    """Store a prescription recorded at the till. Sending the same one again changes nothing."""
    import frappe
    from nexus_pharmacy.api.pos import resolve_till_customer
    from nexus_pharmacy.api.security import PHI_ALLOWED_ROLES, TILL_CALLERS, assert_company_access

    frappe.only_for(list(set(TILL_CALLERS) | PHI_ALLOWED_ROLES))
    payload = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
    till_id = payload.get("till_prescription_id")
    if not till_id:
        frappe.throw("till_prescription_id is required.")
    company = assert_company_access(payload.get("company"))
    existing = frappe.db.get_value("Prescription", {"till_prescription_id": till_id}, ["name", "company"], as_dict=True)
    if existing:
        if existing["company"] != company:
            frappe.throw("This prescription number is already in use.")
        return {"status": "duplicate_ignored", "prescription": existing["name"]}

    # Who wrote it down: a real person, allowed to handle prescriptions.
    recorded_by = str(payload.get("recorded_by") or "")
    if not frappe.db.exists("User", recorded_by) or not set(frappe.get_roles(recorded_by)) & PHI_ALLOWED_ROLES:
        frappe.throw("A prescription must be recorded by a pharmacist or manager.")
    items = payload.get("items") or []
    if not items or len(items) > 100 or any(not 0 < float(r.get("qty") or 0) <= 100_000 for r in items):
        frappe.throw("A prescription needs at least one medicine, each with a quantity above zero.")
    if frappe.utils.getdate(payload.get("prescription_date")) > frappe.utils.add_days(frappe.utils.getdate(), 1):
        frappe.throw("The prescription date is in the future.")

    # The phone tells two patients with the same name apart.
    phone = (payload.get("patient_phone") or "").strip()
    patient = resolve_till_customer(payload.get("patient_name"), phone)
    if patient == "Walk-in Customer" or not phone:
        frappe.throw("A prescription needs the patient's name and phone.")
    if not frappe.db.get_value("Customer", patient, "mobile_no"):
        frappe.db.set_value("Customer", patient, "mobile_no", phone)
    national_id = (payload.get("patient_national_id") or "").strip()
    if national_id and not frappe.db.get_value("Customer", patient, "national_id_optional"):
        frappe.db.set_value("Customer", patient, "national_id_optional", national_id)

    rx = frappe.get_doc(
        {
            "doctype": "Prescription",
            "till_prescription_id": till_id,
            "recorded_by": recorded_by,
            "company": company,
            "patient": patient,
            "prescriber_name": payload.get("prescriber_name"),
            "prescriber_license_no": payload.get("prescriber_license_no"),
            "prescription_date": payload.get("prescription_date"),
            "items": [
                {k: r.get(k) for k in ("item_code", "qty", "dosage_instructions_ar", "dosage_instructions_en", "warnings")}
                for r in items
            ],
        }
    )
    rx.insert(ignore_permissions=True)

    if payload.get("scan"):
        content = b""
        extension = ""
        try:
            content, extension = decode_scan(payload["scan"])
        except ValueError as exc:
            frappe.throw(str(exc))
        scan: Any = frappe.get_doc(
            {
                "doctype": "File",
                "file_name": f"{rx.name}.{extension}",
                "attached_to_doctype": "Prescription",
                "attached_to_name": rx.name,
                "attached_to_field": "attachment",
                "is_private": 1,
                "content": content,
            }
        ).insert(ignore_permissions=True)
        rx.db_set("attachment", scan.file_url)

    log_audit_event(
        action="prescription_recorded_at_till",
        reference_doctype="Prescription",
        reference_name=rx.name or "",
        after_data={"till_prescription_id": till_id, "recorded_by": recorded_by},
    )
    return {"status": "synced", "prescription": rx.name}


def find_prescription(reference: str, approver_user: str, pin: str) -> dict:
    """One prescription by its exact number. Health data, so a pharmacist's PIN is checked here, not only at the till."""
    import frappe
    from nexus_pharmacy.api.security import PHI_ALLOWED_ROLES, TILL_CALLERS, assert_company_access

    frappe.only_for(list(set(TILL_CALLERS) | PHI_ALLOWED_ROLES))
    reference = (reference or "").strip()
    verify_second_user_pin(approver_user, pin, "view_prescription", "Prescription", reference)
    name = resolve_prescription(reference)
    if not name or not frappe.db.exists("Prescription", name):
        return {"found": False}
    rx: Any = frappe.get_doc("Prescription", name)
    if rx.get("company"):
        assert_company_access(str(rx.get("company")))
        assert_company_access(str(rx.get("company")), user=approver_user)
    return {
        "found": True,
        "prescription": {
            "name": rx.name,
            "till_prescription_id": rx.get("till_prescription_id"),
            "status": rx.status,
            "patient_name": rx.patient_name or rx.patient,
            "patient_phone": frappe.db.get_value("Customer", rx.patient, "mobile_no") or "",
            "prescriber_name": rx.prescriber_name,
            "prescriber_license_no": rx.prescriber_license_no or "",
            "prescription_date": str(rx.prescription_date),
            "items": [
                {
                    "item_code": r.item_code,
                    "qty": float(r.qty or 0),
                    "dispensed_qty": float(r.dispensed_qty or 0),
                    "dosage_instructions_ar": r.dosage_instructions_ar or "",
                    "dosage_instructions_en": r.dosage_instructions_en or "",
                    "warnings": r.warnings or "",
                }
                for r in rx.items
            ],
        },
    }


def get_controlled_drug_register(
    company: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    item_code: str | None = None,
) -> dict:
    """Return regulatory Controlled-Drug Register entries with running balance (RX-03, ROLE-03)."""
    import frappe
    from nexus_pharmacy.api.security import acting_user, assert_company_access, assert_phi_access, mask_sensitive_value

    assert_phi_access()
    if not company:
        frappe.throw("Company is required to view the Controlled-Drug Register.")
    assert_company_access(company)
    filters: dict = {"company": company}
    if item_code:
        filters["item_code"] = item_code
    if from_date and to_date:
        filters["creation"] = ["between", [from_date, f"{to_date} 23:59:59"]]
    rows = frappe.get_all(
        "Controlled Drug Register Entry",
        filters=filters,
        fields=[
            "name",
            "creation as posting_datetime",
            "movement_type",
            "branch_warehouse",
            "item_code",
            "batch_no",
            "qty_change",
            "running_balance",
            "prescription",
            "prescriber_name",
            "patient_name",
            "patient_national_id",
            "pharmacist",
            "pos_invoice",
            "voucher_type",
            "voucher_no",
        ],
        order_by="creation asc",
        limit=2001,
    )
    can_unmask = bool(set(frappe.get_roles(acting_user() or "Guest")) & {"System Manager", "Pharmacy Owner"})
    for r in rows:
        change = float(r.get("qty_change") or 0)
        r["qty_in"], r["qty_out"] = max(0.0, change), max(0.0, -change)
        if r.get("patient_national_id") and not can_unmask:
            r["patient_national_id"] = mask_sensitive_value(str(r["patient_national_id"]))
    # A register that is cut short must say so: an inspector would take it for the whole.
    return {"count": min(len(rows), 2000), "entries": rows[:2000], "truncated": len(rows) > 2000}


def fetch_national_erx(
    erx_id: str,
    national_id: str,
    country_pack: str = "Saudi Arabia",
) -> dict:
    """Fetch a national e-Prescription from Wasfaty/NPHIES (Saudi) or E-Rezept (Germany) (RX-05)."""
    import frappe
    from nexus_pharmacy.api.security import assert_phi_access

    assert_phi_access()
    clean_id = (erx_id or "").strip()
    if not clean_id:
        frappe.throw("e-Prescription ID is required.")
    gateway = "Wasfaty / NPHIES" if country_pack == "Saudi Arabia" else "E-Rezept (TI)" if country_pack == "Germany" else "National e-Rx"
    # No gateway is connected yet. Never answer with a made-up prescriber: it could end up on a real prescription.
    return {
        "gateway": gateway,
        "erx_id": clean_id,
        "status": "not_connected",
        "items": [],
        "note": f"{gateway} is not connected yet. Record the prescription by hand.",
    }


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        sync_prescription = frappe.whitelist(methods=["POST"])(sync_prescription)
        find_prescription = frappe.whitelist(methods=["POST"])(find_prescription)
        get_controlled_drug_register = frappe.whitelist(methods=["POST"])(get_controlled_drug_register)
        fetch_national_erx = frappe.whitelist(methods=["POST"])(fetch_national_erx)
except ImportError:
    pass
