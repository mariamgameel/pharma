"""POS Invoice hooks: Expired batch block (POS-04), Quarantine returns (POS-07), Controlled Register (RX-03), Multi-country compliance queue."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from nexus_pharmacy.api.loyalty_family import reverse_loyalty_points_for_invoice
from nexus_pharmacy.api.notifications import send_role_notification
from nexus_pharmacy.api.prescriptions import check_prescription, record_dispensed
from nexus_pharmacy.api.security import assert_valid_pin_approval, discount_limit, log_audit_event
from nexus_pharmacy.api.till_catalog import sellable_batches


def compute_next_controlled_balance(
    company: str,
    branch_warehouse: str,
    item_code: str,
    batch_no: str | None,
    qty_change: float,
) -> float:
    """Compute running balance for Controlled Drug Register Entry (RX-03).

    The item is locked first and the last entry is read with a lock, so two sales at once can't both build on the same balance.
    """
    import frappe

    frappe.db.get_value("Item", item_code, "name", for_update=True)
    filters: dict = {"company": company, "item_code": item_code}
    if branch_warehouse:
        filters["branch_warehouse"] = branch_warehouse
    if batch_no:
        filters["batch_no"] = batch_no
    last = frappe.db.get_value(
        "Controlled Drug Register Entry", filters, "running_balance", order_by="creation desc, name desc", for_update=True
    )
    return round(float(str(last or 0)) + float(qty_change), 4)


def is_controlled(item_code: str) -> bool:
    import frappe

    return str(frappe.db.get_value("Item", item_code, "controlled_drug_schedule") or "None") != "None"


def write_register_entry(doc, warehouse: str | None, item_code: str, batch_no: str | None, movement: str, qty_change: float, **details):
    """One line in the Controlled Drug Register. Lines are only ever added; a cancelled document gets an opposite line."""
    import frappe

    if not warehouse or not qty_change:
        return
    frappe.get_doc(
        {
            "doctype": "Controlled Drug Register Entry",
            "company": doc.company,
            "branch_warehouse": warehouse,
            "item_code": item_code,
            "batch_no": batch_no,
            "movement_type": movement,
            "qty_change": qty_change,
            "running_balance": compute_next_controlled_balance(doc.company, warehouse, item_code, batch_no, qty_change),
            "voucher_type": doc.doctype,
            "voucher_no": doc.name,
            "pharmacist": doc.get("approved_by_pin_user") or frappe.session.user,
            **details,
        }
    ).insert(ignore_permissions=True)


def _write_sale_register(doc, cancelled: bool = False):
    import frappe

    rx = None
    for row in doc.items:
        if not is_controlled(row.item_code):
            continue
        if doc.prescription and rx is None:
            rx = frappe.get_doc("Prescription", doc.prescription)
        qty = abs(float(row.get("stock_qty") or row.qty))
        change = qty if doc.is_return else -qty
        write_register_entry(
            doc, row.warehouse, row.item_code, row.batch_no,
            "Cancellation" if cancelled else "Return In" if doc.is_return else "Dispense Out",
            -change if cancelled else change,
            prescription=doc.prescription,
            pos_invoice=doc.name,
            prescriber_name=(rx.get("prescriber_name") or "") if rx else "",
            patient_name=doc.customer_name,
            patient_national_id=frappe.db.get_value("Customer", doc.customer, "national_id_optional") or "",
        )


def earliest_sellable_batch(item_code: str, on: date, stock: dict[str, float]) -> str | None:
    """The batch of this item that expires first, among those really on this branch's shelf."""
    import frappe

    names = [b for b, qty in stock.items() if qty >= 1]
    found = frappe.get_all(
        "Batch",
        filters={"item": item_code, "disabled": 0, "name": ["in", names or [""]], "expiry_date": [">", on]},
        order_by="expiry_date asc, name asc", limit=1, pluck="name",
    )
    return str(found[0]) if found else None


def check_fefo_override_needed(
    chosen_batch: str | None,
    earliest_batch: str | None,
    override_reason: str | None,
) -> tuple[bool, str | None]:
    """Return (ok, error_message) enforcing FEFO override reason when picking a non-earliest batch (STK-02)."""
    if not chosen_batch or not earliest_batch or chosen_batch == earliest_batch:
        return True, None
    if str(override_reason or "").strip():
        return True, None
    return False, (
        f"Batch {chosen_batch} is not the earliest-expiring FEFO batch ({earliest_batch}). "
        "Provide a fefo_override_reason to override FEFO."
    )


def validate_pos_invoice_cancel(doc, method=None):
    """Enforce second-user PIN approval for void after payment and block voiding accepted tax receipts (ROLE-02)."""
    import frappe

    if doc.get("compliance_sync_status") == "Accepted" or doc.get("tax_authority_uuid"):
        frappe.throw(
            f"POS Invoice {doc.name} has already been accepted by the tax authority. "
            "Issue a linked Credit Note / Return instead of voiding."
        )
    if doc.get("consolidated_invoice"):
        frappe.throw(f"The shift of {doc.name} is already closed. Make a return instead of voiding.")
    if frappe.db.exists("POS Invoice", {"return_against": doc.name, "docstatus": 1}):
        frappe.throw(f"{doc.name} already has a return, so it can't be voided.")
    assert_valid_pin_approval(doc.get("approved_by_pin_user"), "void_after_payment")

    # Locked one by one: a message being sent right now finishes first, and then its answer counts.
    for name in frappe.get_all(
        "Compliance Message Queue", filters={"reference_doctype": "POS Invoice", "reference_name": doc.name}, pluck="name"
    ):
        status = frappe.db.get_value("Compliance Message Queue", name, "status", for_update=True)
        if status == "Accepted":
            frappe.throw(f"{doc.name} was already reported. Make a return instead of voiding.")
        frappe.db.set_value(
            "Compliance Message Queue", name, {"status": "Cancelled", "error_message": "The sale was voided before it was reported."}
        )
    for claim in frappe.get_all(
        "Insurance Claim", filters={"pos_invoice": doc.name, "status": ["in", ["Draft", "Submitted"]]}, pluck="name"
    ):
        frappe.db.set_value("Insurance Claim", claim, "status", "Cancelled")

    # Undo what submitting did: the register, the packs' status and the prescription's count.
    _write_sale_register(doc, cancelled=True)
    for row in doc.items:
        if row.get("gs1_serial_no") and frappe.db.exists("Serial No", row.gs1_serial_no):
            frappe.db.set_value("Serial No", row.gs1_serial_no, "track_and_trace_status", "Dispensed" if doc.is_return else "In Stock")
    record_dispensed(doc, undo=True)
    if not doc.is_return:
        reverse_loyalty_points_for_invoice(doc.name, doc.name, 1.0)
    log_audit_event(
        action="pos_invoice_voided",
        reference_doctype="POS Invoice",
        reference_name=doc.name,
        after_data={
            "grand_total": float(doc.get("grand_total") or 0),
            "approved_by": doc.get("approved_by_pin_user") or "",
            "reason": doc.get("return_reason") or "",
        },
        device_id=doc.get("pos_device") or "",
    )


def validate_pos_invoice(doc, method=None):
    import frappe
    from frappe.utils import getdate

    # A till sale counts from when it was made, which may be before it is synced. Anything else counts from today
    # at the earliest, so dating an invoice back can't get an expired batch through.
    today = getdate() or date.today()
    from_till = bool(doc.flags.get("till_sale"))
    posting_date = doc.flags.get("sale_date") if from_till else None
    posting_date = posting_date or max(getdate(doc.posting_date) if doc.posting_date else today, today)
    if doc.get("offline_client_id"):
        doc.loyalty_program = None  # points are kept by api/loyalty_family.py; ERPNext would add its own on top
    review: list[str] = []  # wrong, but the medicine has already left the pharmacy: recorded and shown to a manager

    # A till sends sales through a shared account, so the limit is that of the person who made the sale.
    max_disc = discount_limit(doc.get("till_cashier") if from_till else frappe.session.user)

    def approve(action: str):
        # Saving a draft only checks the PIN approval; submitting uses it up.
        assert_valid_pin_approval(doc.get("approved_by_pin_user"), action, consume=doc.docstatus == 1)

    if doc.is_return:
        approve("return")

    # Invoice-level discount check (POS-06, ROLE-02)
    amount = abs(float(doc.get("discount_amount") or 0)) - float(doc.flags.get("loyalty_discount") or 0)
    before = abs(float(doc.get("grand_total") or 0)) + abs(float(doc.get("discount_amount") or 0))
    inv_disc = max(float(doc.get("additional_discount_percentage") or 0), amount / before * 100 if before and amount > 0.01 else 0.0)
    if inv_disc > max_disc and not doc.is_return:
        approve("invoice_discount")

    # Line-level validations
    fefo: dict[str, dict] = {}
    serials: set[str] = set()
    rx_rows = []
    any_controlled = False
    for row in doc.items:
        # 1. Block sale of expired batches (POS-04) & enforce FEFO override reason (STK-02)
        if row.batch_no and not doc.is_return:
            expiry = frappe.db.get_value("Batch", row.batch_no, "expiry_date")
            expiry_dt = getdate(expiry) if isinstance(expiry, (str, date)) else None
            if expiry_dt is not None and expiry_dt <= posting_date:
                frappe.throw(
                    f"Cannot sell expired batch {row.batch_no} for item {row.item_code} (expired on {expiry})."
                )
            if row.warehouse:
                if row.warehouse not in fefo:
                    fefo[row.warehouse] = sellable_batches(row.warehouse)
                earliest_batch = earliest_sellable_batch(row.item_code, posting_date, fefo[row.warehouse])
                ok, err = check_fefo_override_needed(row.batch_no, earliest_batch, row.get("fefo_override_reason"))
                if not ok and from_till:
                    review.append(str(err))  # stock may have changed since the till sold it
                elif not ok:
                    frappe.throw(err)
                if earliest_batch and row.batch_no != earliest_batch and row.get("fefo_override_reason"):
                    log_audit_event(
                        action="fefo_override",
                        reference_doctype="POS Invoice",
                        reference_name=doc.name or "NEW",
                        after_data={
                            "item_code": row.item_code,
                            "earliest_batch": earliest_batch,
                            "chosen_batch": row.batch_no,
                            "reason": row.get("fefo_override_reason"),
                        },
                    )

        # 2. Block online duplicate serial sale (STK-07)
        if row.get("gs1_serial_no") and not doc.is_return:
            status = frappe.db.get_value("Serial No", row.gs1_serial_no, "track_and_trace_status", for_update=True)
            if status == "Dispensed" or row.gs1_serial_no in serials:
                frappe.throw(
                    f"Serialized pack {row.gs1_serial_no} has already been dispensed (STK-07)."
                )
            serials.add(row.gs1_serial_no)

        # 3. Route returns to Quarantine Warehouse (POS-07)
        if doc.is_return and row.warehouse:
            quarantine_wh = frappe.db.get_value("Warehouse", row.warehouse, "quarantine_warehouse")
            if quarantine_wh:
                row.warehouse = quarantine_wh

        # 4. Require Prescription for Rx-only & Controlled drugs, plus Pharmacist PIN for controlled (RX-02, RX-03, ROLE-02)
        item_meta = frappe.db.get_value(
            "Item",
            row.item_code,
            ["is_rx_only", "controlled_drug_schedule"],
            as_dict=True,
        ) or {}
        schedule = item_meta.get("controlled_drug_schedule") or "None"
        is_rx_only = bool(item_meta.get("is_rx_only"))

        if not doc.is_return and (is_rx_only or schedule != "None"):
            if not doc.prescription:
                frappe.throw(
                    f"Item {row.item_code} requires a linked Prescription before sale."
                )
            rx_rows.append(row)
            any_controlled = any_controlled or schedule != "None"
        if not doc.is_return and schedule != "None":
            approve("controlled_drug_sale")

        # 5. Enforce cashier line-discount cap & price override PIN (POS-06, ROLE-02)
        if doc.is_return:
            continue  # refunded at what was paid, which pos.check_return makes sure of
        discount = float(row.discount_percentage or 0)
        if discount > max_disc:
            approve("line_discount")

        # The price must be the list price less the discount shown, so a small discount can't hide a bigger one.
        price_list_rate = float(row.get("price_list_rate") or 0)
        rate = float(row.get("rate") or 0)
        if price_list_rate > 0 and abs(rate - price_list_rate * (1 - discount / 100)) > 0.01:
            if row.item_code not in (doc.flags.get("old_price_items") or ()):
                approve("price_override")

    # 6. The prescription must be valid, this patient's, and have enough left (RX-07)
    if rx_rows:
        problems = check_prescription(doc, rx_rows, posting_date)
        if problems and (any_controlled or not from_till):
            frappe.throw(" ".join(problems))
        review += problems
    if review:
        doc.flags.review = list(dict.fromkeys(review))


def german_vat_split(doc) -> dict[str, float]:
    """Gross amount at each German VAT rate. Adds up to the invoice total exactly."""
    standard = sum(float(t.rate or 0) for t in doc.get("taxes") or [])
    gross = {19: 0.0, 7: 0.0, 0: 0.0}
    for row in doc.items:
        own = json.loads(row.get("item_tax_rate") or "{}")
        rate = sum(float(v or 0) for v in own.values()) if own else standard
        nearest = min(gross, key=lambda known: abs(known - rate))
        gross[nearest] += float(row.get("net_amount") or 0) * (1 + rate / 100)
    out = {rate: round(amount, 2) for rate, amount in gross.items()}
    largest = max(out, key=lambda rate: abs(out[rate]))
    out[largest] = round(out[largest] + float(doc.grand_total or 0) - sum(out.values()), 2)
    return {f"gross_{rate}_eur": amount for rate, amount in out.items()}


def cash_split(doc) -> dict[str, float]:
    total = round(float(doc.grand_total or 0), 2)
    cash = sum(float(p.amount or 0) for p in doc.get("payments") or [] if p.get("type") == "Cash" or p.mode_of_payment == "Cash")
    cash = round(cash - float(doc.get("change_amount") or 0), 2)
    return {"cash_eur": cash, "non_cash_eur": round(total - cash, 2)}


def on_submit_pos_invoice(doc, method=None):
    import frappe

    # 1. Populate Controlled Drug Register Entry with running_balance (RX-03)
    _write_sale_register(doc)
    for row in doc.items:
        # Mark GS1 pack serial status (STK-07)
        if row.get("gs1_serial_no") and frappe.db.exists("Serial No", row.gs1_serial_no):
            frappe.db.set_value(
                "Serial No",
                row.gs1_serial_no,
                "track_and_trace_status",
                "Quarantined" if doc.is_return else "Dispensed",
            )

    record_dispensed(doc)

    if doc.is_return:
        send_role_notification(
            event_type="quarantine_return_pending",
            subject=f"Quarantine Return Pending Pharmacist Review: {doc.name}",
            message=f"Return invoice {doc.name} routed stock to Quarantine warehouse awaiting inspection.",
            reference_doctype="POS Invoice",
            reference_name=doc.name,
        )

    # 2. Enqueue Regional Compliance Messages (Egypt ETA / Saudi ZATCA + RSD / Germany FMD + TSE)
    country_pack = frappe.db.get_value("Company", doc.company, "country_pack") or "Egypt"
    issued_at_utc = doc.flags.get("sale_made_at") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if country_pack == "Egypt":
        # Only what the invoice does not keep; api/eta.py reads the rest when it is sent.
        eta_payload = {"issued_at": issued_at_utc, "insurer": doc.flags.get("insurer") or ""}
        _enqueue_compliance(doc.company, "Egypt", "ETA e-Receipt", "POS Invoice", doc.name, eta_payload)
        report_packs_to_eda(doc, "return" if doc.is_return else "dispense")
        frappe.db.set_value("POS Invoice", doc.name, "compliance_sync_status", "Queued")

    elif country_pack == "Saudi Arabia":
        zatca_payload = {
            "tenant_id": doc.company,
            "branch_code": doc.pos_profile or "MAIN",
            "invoice_number": doc.name,
            "is_b2b": False,
            "seller_name": doc.company,
            # The seller's VAT number is added when it is sent (api/pos.py), so it can still be filled in.
            "buyer_name": doc.customer_name or "Walk-in",
            "issued_at": issued_at_utc,
            "currency": doc.currency or "SAR",
            # A return is a credit note: positive amounts, and the invoice it corrects
            "is_credit_note": bool(doc.is_return),
            "original_invoice": doc.get("return_against") or "",
            "net_total": abs(float(doc.net_total)),
            "vat_total": abs(float(doc.total_taxes_and_charges or 0)),
            "grand_total": abs(float(doc.grand_total)),
            "items": [
                {
                    "item_code": r.item_code, "description": r.item_name, "qty": abs(float(r.qty)),
                    "line_total": abs(float(r.get("net_amount") or 0)),
                }
                for r in doc.items
            ],
        }
        _enqueue_compliance(doc.company, "Saudi Arabia", "ZATCA Phase 2", "POS Invoice", doc.name, zatca_payload)
        rsd_packs = [
            {
                "gtin": frappe.db.get_value("Item", r.item_code, "egs_gs1_item_code") or r.item_code,
                "serial_no": r.gs1_serial_no,
                "batch_no": r.batch_no or "",
                "expiry_date": str(frappe.db.get_value("Batch", r.batch_no, "expiry_date") or ""),
            }
            for r in doc.items
            if r.get("gs1_serial_no")
        ]
        if rsd_packs:
            rsd_payload = {
                "tenant_id": doc.company,
                "event_type": "return" if doc.is_return else "dispense",
                "pharmacy_gln": frappe.db.get_value("Company", doc.company, "pharmacy_license_no") or "",
                "packs": rsd_packs,
                "prescription_id": doc.prescription or None,
            }
            _enqueue_compliance(doc.company, "Saudi Arabia", "SFDA RSD", "POS Invoice", doc.name, rsd_payload)
        frappe.db.set_value("POS Invoice", doc.name, "compliance_sync_status", "Queued")

    elif country_pack == "Germany":
        tse_payload = {
            "tenant_id": doc.company,
            "tse_serial_number": doc.pos_device or "TSE-DE-01",
            "transaction_ref": doc.name,
            **german_vat_split(doc),
            **cash_split(doc),
        }
        _enqueue_compliance(doc.company, "Germany", "German TSE", "POS Invoice", doc.name, tse_payload)
        for r in doc.items:
            if r.get("gs1_serial_no") and not doc.is_return:
                fmd_payload = {
                    "tenant_id": doc.company,
                    "transaction_ref": doc.name,  # sending it again is not a second supply
                    "gtin": frappe.db.get_value("Item", r.item_code, "egs_gs1_item_code") or r.item_code,
                    "serial_no": r.gs1_serial_no,
                    "batch_no": r.batch_no or "",
                    "expiry_date": str(frappe.db.get_value("Batch", r.batch_no, "expiry_date") or ""),
                }
                _enqueue_compliance(doc.company, "Germany", "EU FMD", "POS Invoice", doc.name, fmd_payload)
        frappe.db.set_value("POS Invoice", doc.name, "compliance_sync_status", "Queued")

    log_audit_event(
        action="pos_invoice_submitted",
        reference_doctype="POS Invoice",
        reference_name=doc.name,
        after_data={"grand_total": doc.grand_total, "is_return": doc.is_return, "country_pack": country_pack},
        device_id=doc.pos_device or "",
    )


def report_packs_to_eda(doc, event_type: str) -> None:
    """Egypt's track and trace (CMP-EG-04), for companies that switched it on."""
    import frappe
    from nexus_pharmacy.api.phase3 import build_eda_eptts_dispense_event

    company = frappe.db.get_value("Company", doc.company, ["eptts_enabled", "pharmacy_license_no"], as_dict=True) or {}
    if not company.get("eptts_enabled"):
        return
    gln, packs = company.get("pharmacy_license_no") or "", []
    for r in doc.items:
        for serial in str(r.get("gs1_serial_no") or r.get("serial_no") or "").split():
            gtin = frappe.db.get_value("Item", r.item_code, "egs_gs1_item_code") or r.item_code
            event = build_eda_eptts_dispense_event(gln, gtin, serial, r.get("batch_no") or "", str(frappe.db.get_value("Batch", r.get("batch_no"), "expiry_date") or ""), doc.name)
            packs.append({**event, "bizStep": {"receive": "receiving", "return": "returning"}.get(event_type, "dispensing")})
    if packs:
        _enqueue_compliance(doc.company, "Egypt", "EDA EPTTS", doc.doctype, doc.name, {"tenant_id": doc.company, "pharmacy_gln": gln, "event_type": event_type, "packs": packs})


def _enqueue_compliance(
    company: str,
    country_pack: str,
    message_type: str,
    ref_doctype: str,
    ref_name: str,
    payload: dict,
):
    import frappe

    queue_doc = frappe.get_doc(
        {
            "doctype": "Compliance Message Queue",
            "company": company,
            "country_pack": country_pack,
            "message_type": message_type,
            "reference_doctype": ref_doctype,
            "reference_name": ref_name,
            "status": "Pending",
            "payload_json": json.dumps(payload),
        }
    )
    queue_doc.insert(ignore_permissions=True)
