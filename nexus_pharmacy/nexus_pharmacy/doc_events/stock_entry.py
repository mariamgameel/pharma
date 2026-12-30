"""Stock Entry, Purchase Receipt & Delivery Order hooks: Adjustments (STK-06), Controlled Register In/Adj (RX-03), Delivery Rx Gate (DEL-02)."""

from __future__ import annotations

from nexus_pharmacy.api.security import assert_valid_pin_approval
from nexus_pharmacy.doc_events.pos_invoice import is_controlled, write_register_entry

ADJUSTMENT_TYPES = ("Material Issue", "Material Receipt")


def adjustment_needs_pin(value: float, threshold: float, controlled: bool, unpriced: bool) -> bool:
    """Controlled drugs always; stock appearing without a value too, since its worth can't be judged from the entry."""
    return controlled or unpriced or abs(value) > threshold


def _pin_threshold(company: str) -> float:
    import frappe

    raw = frappe.db.get_value("Company", company, "stock_adjustment_pin_threshold")
    return float(raw) if isinstance(raw, (int, float, str)) and raw != "" else 500.0


def validate_stock_entry(doc, method=None):
    import frappe

    if doc.flags.get("supplier_bonus"):
        return  # posted by the purchase receipt itself, which checks it
    kind = doc.stock_entry_type
    if kind in ADJUSTMENT_TYPES and not doc.get("adjustment_reason_code"):
        frappe.throw("Adjustment Reason Code (Damage, Expiry, Theft, Sample, etc.) is mandatory for stock adjustments.")
    if kind in ADJUSTMENT_TYPES or kind == "Repack":
        value = max(abs(float(doc.total_outgoing_value or 0)), abs(float(doc.total_incoming_value or 0)))
        controlled = any(is_controlled(row.item_code) for row in doc.items)
        unpriced = kind == "Material Receipt" and any(not float(row.get("basic_rate") or 0) for row in doc.items)
        if adjustment_needs_pin(value, _pin_threshold(doc.company), controlled, unpriced):
            assert_valid_pin_approval(doc.get("approved_by_pin_user"), "stock_adjustment", consume=doc.docstatus == 1)


def _stock_moves(doc) -> list[tuple]:
    """(warehouse, row, movement, change) for every controlled line, out of one warehouse and into the other."""
    moves = []
    for row in doc.items:
        if not is_controlled(row.item_code):
            continue
        qty = abs(float(row.get("transfer_qty") or row.qty))
        moving = bool(row.s_warehouse and row.t_warehouse)
        if row.s_warehouse:
            moves.append((row.s_warehouse, row, "Transfer Out" if moving else "Adjustment", -qty))
        if row.t_warehouse:
            moves.append((row.t_warehouse, row, "Transfer In" if moving else "Adjustment", qty))
    return moves


def on_submit_stock_entry(doc, method=None):
    """Record every movement of a controlled drug, transfers included, in the register (RX-03)."""
    for warehouse, row, movement, change in _stock_moves(doc):
        write_register_entry(doc, warehouse, row.item_code, row.batch_no, movement, change)


def on_cancel_stock_entry(doc, method=None):
    for warehouse, row, _movement, change in _stock_moves(doc):
        write_register_entry(doc, warehouse, row.item_code, row.batch_no, "Cancellation", -change)


def validate_stock_reconciliation(doc, method=None):
    """A reconciliation can rewrite any stock, so it follows the same rule as an adjustment."""
    controlled = any(is_controlled(row.item_code) for row in doc.items)
    if adjustment_needs_pin(float(doc.get("difference_amount") or 0), _pin_threshold(doc.company), controlled, False):
        assert_valid_pin_approval(doc.get("approved_by_pin_user"), "stock_adjustment", consume=doc.docstatus == 1)


def _reconciliation_register(doc, cancelled: bool):
    for row in doc.items:
        change = float(row.qty or 0) - float(row.get("current_qty") or 0)
        if change and is_controlled(row.item_code):
            write_register_entry(
                doc, row.warehouse, row.item_code, row.batch_no, "Cancellation" if cancelled else "Adjustment", -change if cancelled else change
            )


def on_submit_stock_reconciliation(doc, method=None):
    _reconciliation_register(doc, cancelled=False)


def on_cancel_stock_reconciliation(doc, method=None):
    _reconciliation_register(doc, cancelled=True)


def bonus_problem(qty: float, bonus: float, is_return: bool) -> str | None:
    if bonus < 0:
        return "Bonus quantity can't be negative."
    if bonus and is_return:
        return "A purchase return can't have a bonus quantity."
    if bonus > abs(qty):
        return "Bonus quantity can't be more than the quantity bought."
    return None


def validate_purchase_receipt(doc, method=None):
    import frappe

    for row in doc.items:
        problem = bonus_problem(float(row.qty or 0), float(row.get("bonus_qty") or 0), bool(doc.get("is_return")))
        if problem:
            frappe.throw(f"{row.item_code}: {problem}")


def _purchase_register(doc, cancelled: bool):
    for row in doc.items:
        qty = float(row.get("stock_qty") or row.qty)
        if qty and is_controlled(row.item_code):
            movement = "Cancellation" if cancelled else "Purchase In" if qty > 0 else "Purchase Return"
            write_register_entry(doc, row.warehouse, row.item_code, row.batch_no, movement, -qty if cancelled else qty)


def on_submit_purchase_receipt(doc, method=None):
    """Record Controlled Drug Register Purchase In entries (RX-03) and mark incoming serials In Stock (STK-07)."""
    import frappe

    # Bonus units are not counted here: the stock entry below records its own line for them.
    _purchase_register(doc, cancelled=False)
    for row in doc.items:
        if row.get("serial_no"):
            for sn in str(row.serial_no).splitlines():
                sn_clean = sn.strip()
                if sn_clean and frappe.db.exists("Serial No", sn_clean):
                    frappe.db.set_value("Serial No", sn_clean, "track_and_trace_status", "In Stock")
    if frappe.db.get_value("Company", doc.company, "country_pack") == "Egypt":
        from nexus_pharmacy.doc_events.pos_invoice import report_packs_to_eda

        report_packs_to_eda(doc, "receive")

    # PUR-03: Auto-post bonus_qty into batch stock as zero-cost Material Receipt
    bonus_lines = [
        {
            "item_code": row.item_code,
            "qty": float(row.get("bonus_qty") or 0),
            "t_warehouse": row.warehouse,
            "batch_no": row.batch_no,
            "use_serial_batch_fields": 1 if row.batch_no else 0,
            "basic_rate": 0.0,
            "set_basic_rate_manually": 1,
            "allow_zero_valuation_rate": 1,
        }
        for row in doc.items
        if float(row.get("bonus_qty") or 0) > 0 and row.warehouse
    ]
    if bonus_lines:
        bonus_se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "company": doc.company,
                "adjustment_reason_code": "Sample",
                "bonus_purchase_receipt": doc.name,
                "remarks": f"Auto-posted supplier bonus units from Purchase Receipt {doc.name}",
                "items": bonus_lines,
            }
        )
        bonus_se.flags.supplier_bonus = True
        bonus_se.insert(ignore_permissions=True)
        bonus_se.submit()


def on_cancel_purchase_receipt(doc, method=None):
    import frappe

    for name in frappe.get_all("Stock Entry", filters={"bonus_purchase_receipt": doc.name, "docstatus": 1}, pluck="name"):
        bonus = frappe.get_doc("Stock Entry", name)
        bonus.flags.ignore_permissions = True
        bonus.cancel()
    _purchase_register(doc, cancelled=True)


def _updates_stock(doc) -> bool:
    return bool(doc.get("update_stock"))


def on_submit_purchase_invoice(doc, method=None):
    if _updates_stock(doc):
        _purchase_register(doc, cancelled=False)


def on_cancel_purchase_invoice(doc, method=None):
    if _updates_stock(doc):
        _purchase_register(doc, cancelled=True)


def block_controlled_outside_pos(doc, method=None):
    """Controlled drugs leave only through a POS Invoice, which checks the prescription and writes the register."""
    import frappe

    if doc.doctype == "Sales Invoice" and (doc.get("is_consolidated") or not _updates_stock(doc)):
        return  # a consolidated invoice only repeats POS invoices that were already checked
    for row in doc.items:
        if is_controlled(row.item_code):
            frappe.throw(f"{row.item_code} is a controlled drug. Sell it with a POS Invoice and its prescription.")


def validate_delivery_order(doc, method=None):
    """Enforce DEL-02: Delivery Orders with Rx items or prescription scans require Pharmacist approval before confirmation."""
    import frappe
    from nexus_pharmacy.api.delivery import verify_order_can_confirm

    if doc.get("status") != "Cancelled":
        for row in doc.get("items") or []:
            rx_only, schedule = frappe.db.get_value("Item", row.item_code, ["is_rx_only", "controlled_drug_schedule"]) or (0, None)
            if (schedule or "None") != "None":
                frappe.throw(f"{row.item_code} is a controlled drug. It must be handed over in the pharmacy, not delivered.")
            if rx_only:
                doc.has_rx_items = 1
    if doc.get("status") == "New" and doc.get("has_rx_items"):
        doc.status = "Rx Review"
    if doc.get("status") == "Delivered" and not doc.get("pos_invoice"):
        frappe.throw("An order becomes Delivered when the till records its payment.")

    if doc.get("status") in ("Confirmed", "Picking", "Out for Delivery", "Delivered"):
        ok, msg = verify_order_can_confirm(doc.as_dict())
        if not ok:
            frappe.throw(msg)
