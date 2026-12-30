"""Inter-Branch Batch Transfers (BR-02) and Min/Max Suggested Purchase Orders (PUR-02, STK-04)."""

from __future__ import annotations

import json
import math
from typing import Any, cast


def calculate_suggested_reorder_qty(
    current_stock: float,
    min_level: float,
    max_level: float,
    pending_po_qty: float = 0.0,
) -> float:
    """Calculate suggested purchase order quantity when stock + incoming < min_level."""
    effective_stock = current_stock + pending_po_qty
    if effective_stock >= min_level:
        return 0.0
    target = max(max_level, min_level)
    return round(max(0.0, target - effective_stock), 2)


MAX_MARKDOWN_DAYS = 90
NEAR_EXPIRY_DAYS = 180


def _assert_transfer_role() -> None:
    from nexus_pharmacy.api.security import STOCK_ROLES, require_role

    require_role(STOCK_ROLES)


def read_lines(raw: str | list | None, what: str = "item") -> list[dict]:
    """Lines from a request, each with an item and a sane quantity above zero. Raises ValueError otherwise."""
    lines = json.loads(raw) if isinstance(raw, str) else list(raw or [])
    if not isinstance(lines, list) or not lines or len(lines) > 500:
        raise ValueError(f"Give between 1 and 500 {what} lines.")
    out = []
    for line in lines:
        code = str(line.get("item_code") or "").strip()
        qty = float(line.get("qty") or 0)
        if not code or not math.isfinite(qty) or not 0 < qty < 1_000_000:
            raise ValueError(f"Invalid {what} line: {code or '(no item)'}, quantity {line.get('qty')}.")
        out.append({**line, "item_code": code, "qty": qty})
    return out


def _lines(raw: str | list | None, what: str = "item") -> list[dict]:
    import frappe

    try:
        return read_lines(raw, what)
    except (ValueError, TypeError, AttributeError) as exc:
        frappe.throw(str(exc))
        return []


def _check_batch(item_code: str, batch_no: str | None) -> None:
    import frappe

    if batch_no:
        if frappe.db.get_value("Batch", batch_no, "item") != item_code:
            frappe.throw(f"Batch {batch_no} does not belong to {item_code}.")
    elif frappe.db.get_value("Item", item_code, "has_batch_no"):
        frappe.throw(f"Choose a batch for {item_code}.")


def _check_supplier(supplier: str) -> None:
    import frappe

    if frappe.db.get_value("Supplier", supplier, "disabled") != 0:
        frappe.throw(f"Supplier {supplier} was not found or is disabled.")


def create_branch_transfer_dispatch(
    company: str,
    source_warehouse: str,
    in_transit_warehouse: str,
    items_json: str | list[dict],
) -> dict:
    """Dispatch batch-tracked stock from one branch into In-Transit warehouse (BR-02)."""
    import frappe
    from nexus_pharmacy.api.security import assert_warehouse_access, log_audit_event

    _assert_transfer_role()
    items = _lines(items_json)
    assert_warehouse_access(source_warehouse, company)
    if in_transit_warehouse == source_warehouse or frappe.db.get_value("Warehouse", in_transit_warehouse, "company") != company:
        frappe.throw("Choose an in-transit warehouse of the same company.")
    for row in items:
        _check_batch(row["item_code"], row.get("batch_no"))
    se = frappe.get_doc(
        {
            "doctype": "Stock Entry",
            "stock_entry_type": "Material Transfer",
            "company": company,
            "add_to_transit": 1,
            "items": [
                {
                    "item_code": row["item_code"],
                    "qty": float(row["qty"]),
                    "batch_no": row.get("batch_no"),
                    "use_serial_batch_fields": 1 if row.get("batch_no") else 0,
                    "s_warehouse": source_warehouse,
                    "t_warehouse": in_transit_warehouse,
                }
                for row in items
            ],
        }
    )
    se.insert(ignore_permissions=True)
    se.submit()
    log_audit_event(
        action="branch_transfer_dispatched",
        reference_doctype="Stock Entry",
        reference_name=(se.name or ""),
        after_data={"from": source_warehouse, "transit": in_transit_warehouse, "lines": len(items)},
    )
    return {"stock_entry": (se.name or ""), "status": "In Transit"}


def split_received(rows: list[dict], received: dict[str, float]) -> list[float]:
    """How much of each dispatched row arrived. Raises ValueError for a negative count or more than was sent.

    A count is given per item and batch (or per item) and is shared out over the rows with that key, so the same
    count is never used twice. Rows that were not counted are taken as fully received.
    """
    pools: dict[str, float] = {}
    for key, qty in received.items():
        value = float(qty)
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"Invalid received quantity for {key}.")
        pools[key] = value
    out = []
    for row in rows:
        batch_key = f"{row['item_code']}:{row['batch_no']}" if row.get("batch_no") else row["item_code"]
        key = batch_key if batch_key in pools else row["item_code"]
        if key not in pools:
            out.append(row["open_qty"])
            continue
        take = min(pools[key], row["open_qty"])
        pools[key] = round(pools[key] - take, 6)
        out.append(take)
    extra = [k for k, left in pools.items() if left > 0.001]
    if extra:
        raise ValueError(f"More was received than is still on its way: {', '.join(extra)}.")
    return out


def receive_branch_transfer(
    outgoing_stock_entry: str,
    destination_warehouse: str,
    received_quantities_json: str | dict | None = None,
) -> dict:
    """Receive in-transit transfer at destination branch and report any discrepancies (BR-02)."""
    import frappe
    from nexus_pharmacy.api.notifications import send_role_notification
    from nexus_pharmacy.api.security import assert_warehouse_access, log_audit_event

    _assert_transfer_role()

    # Locked, so the same delivery can't be booked in twice at the same moment.
    outgoing = frappe.get_doc("Stock Entry", outgoing_stock_entry, for_update=True)
    assert_warehouse_access(destination_warehouse, str(outgoing.get("company")))
    if outgoing.docstatus != 1 or not outgoing.get("add_to_transit"):
        frappe.throw(f"{outgoing_stock_entry} is not a dispatched transfer.")
    received_map = (
        json.loads(received_quantities_json)
        if isinstance(received_quantities_json, str)
        else (received_quantities_json or {})
    )

    discrepancies = []
    receipt_items = []
    outgoing_items = cast(list[Any], outgoing.get("items") or [])
    done = dict(
        frappe.db.sql(
            """SELECT ste_detail, SUM(qty) FROM `tabStock Entry Detail`
            WHERE against_stock_entry = %s AND docstatus = 1 GROUP BY ste_detail FOR UPDATE""",
            outgoing.name,
        )
    )
    rows = [
        {"item_code": r.item_code, "batch_no": r.batch_no, "open_qty": max(0.0, float(r.qty) - float(done.get(r.name) or 0))}
        for r in outgoing_items
    ]
    if not any(r["open_qty"] for r in rows):
        frappe.throw(f"Transfer {outgoing_stock_entry} was already received in full.")
    counts: list[float] = []
    try:
        counts = split_received(rows, received_map)
    except (ValueError, TypeError) as exc:
        frappe.throw(str(exc))
    for row, open_row, actual_qty in zip(outgoing_items, rows, counts):
        expected_qty = open_row["open_qty"]
        if abs(actual_qty - expected_qty) > 0.001:
            discrepancies.append(
                {
                    "item_code": row.item_code,
                    "batch_no": row.batch_no,
                    "expected": expected_qty,
                    "received": actual_qty,
                    "variance": round(actual_qty - expected_qty, 2),
                }
            )
        if actual_qty > 0:
            receipt_items.append(
                {
                    "item_code": row.item_code,
                    "qty": actual_qty,
                    "batch_no": row.batch_no,
                    "use_serial_batch_fields": 1 if row.batch_no else 0,
                    "s_warehouse": row.t_warehouse,
                    "t_warehouse": destination_warehouse,
                    # What ERPNext uses to know how much of the transfer is still on its way
                    "against_stock_entry": outgoing.name,
                    "ste_detail": row.name,
                }
            )
    if not receipt_items:
        frappe.throw("Nothing was received. Count at least one item.")

    se = frappe.get_doc(
        {
            "doctype": "Stock Entry",
            "stock_entry_type": "Material Transfer",
            "company": outgoing.get("company"),
            "outgoing_stock_entry": outgoing.name,
            "items": receipt_items,
        }
    )
    se.insert(ignore_permissions=True)
    se.submit()

    log_audit_event(
        action="branch_transfer_received",
        reference_doctype="Stock Entry",
        reference_name=(se.name or ""),
        after_data={"destination": destination_warehouse, "discrepancies": discrepancies},
    )
    if discrepancies:
        send_role_notification(
            event_type="low_stock_alert",
            subject=f"Transfer {outgoing.name} arrived short",
            message="; ".join(f"{d['item_code']}: sent {d['expected']:g}, received {d['received']:g}" for d in discrepancies)[:1000],
            reference_doctype="Stock Entry", reference_name=se.name or "", company=str(outgoing.get("company")),
        )
    return {"stock_entry": (se.name or ""), "discrepancies": discrepancies}


def get_suggested_purchase_orders(warehouse: str) -> list[dict]:
    """Generate suggested PO lines for items below min reorder level at a branch (PUR-02, STK-04)."""
    from nexus_pharmacy.api.security import assert_warehouse_access

    _assert_transfer_role()
    return _suggested_purchase_orders(assert_warehouse_access(warehouse))


def _suggested_purchase_orders(warehouse: str) -> list[dict]:
    import frappe

    reorder_rows = cast(
        list[dict[str, Any]],
        frappe.db.sql(
            """
            SELECT
                ir.parent AS item_code,
                COALESCE(i.brand_name_en, i.item_name) AS brand_name_en,
                ir.warehouse_reorder_level AS min_level,
                ir.warehouse_reorder_qty AS reorder_qty,
                COALESCE(b.actual_qty, 0) AS current_stock,
                COALESCE(b.ordered_qty, 0) AS pending_po_qty
            FROM `tabItem Reorder` ir
            JOIN `tabItem` i ON i.name = ir.parent
            LEFT JOIN `tabBin` b ON b.item_code = ir.parent AND b.warehouse = ir.warehouse
            WHERE ir.warehouse = %s
            """,
            (warehouse,),
            as_dict=True,
        ),
    )

    suggestions = []
    for r in reorder_rows:
        min_lvl = float(r["min_level"] or 0)
        max_lvl = min_lvl + float(r["reorder_qty"] or 0)
        qty = calculate_suggested_reorder_qty(
            current_stock=float(r["current_stock"] or 0),
            min_level=min_lvl,
            max_level=max_lvl,
            pending_po_qty=float(r["pending_po_qty"] or 0),
        )
        if qty > 0:
            suggestions.append(
                {
                    "item_code": r["item_code"],
                    "brand_name_en": r["brand_name_en"],
                    "current_stock": float(r["current_stock"] or 0),
                    "pending_po_qty": float(r["pending_po_qty"] or 0),
                    "min_level": min_lvl,
                    "suggested_qty": qty,
                }
            )
    return suggestions


def list_incoming_transfers(company: str | None = None, warehouse: str | None = None) -> dict:
    """List open in-transit branch transfers and active warehouses for the RBAC transfers screen (BR-02)."""
    import frappe

    from nexus_pharmacy.api.security import resolve_company

    _assert_transfer_role()
    company = resolve_company(company)
    wh_filters: dict[str, Any] = {"is_group": 0, "disabled": 0, "company": company}
    warehouses = frappe.get_all("Warehouse", filters=wh_filters, fields=["name", "warehouse_type"], order_by="name asc")

    se_filters: dict[str, Any] = {"docstatus": 1, "add_to_transit": 1, "stock_entry_type": "Material Transfer", "company": company}
    dispatched = frappe.get_all(
        "Stock Entry",
        filters=se_filters,
        fields=["name", "posting_date", "from_warehouse", "to_warehouse", "per_transferred"],
        order_by="posting_date desc, creation desc",
        limit=50,
    )
    in_transit = []
    for entry in dispatched:
        if float(entry.get("per_transferred") or 0) >= 99.9:
            continue
        if warehouse and entry.get("from_warehouse") == warehouse:
            continue
        items = frappe.get_all(
            "Stock Entry Detail",
            filters={"parent": entry["name"]},
            fields=["item_code", "item_name", "qty", "batch_no", "s_warehouse", "t_warehouse"],
        )
        in_transit.append(
            {
                "name": entry["name"],
                "posting_date": str(entry.get("posting_date") or ""),
                "from_warehouse": entry.get("from_warehouse") or "",
                "in_transit_warehouse": entry.get("to_warehouse") or "",
                "items": [
                    {
                        "item_code": i["item_code"],
                        "item_name": i.get("item_name") or i["item_code"],
                        "qty": float(i.get("qty") or 0),
                        "batch_no": i.get("batch_no") or "",
                    }
                    for i in items
                ],
            }
        )
    return {"warehouses": warehouses, "in_transit": in_transit}


def create_purchase_order_from_suggestions(
    company: str,
    warehouse: str,
    supplier: str,
    items_json: str | list[dict],
) -> dict:
    """Create a Draft Purchase Order from selected reorder suggestions (PUR-02)."""
    import frappe
    from frappe.utils import add_days, nowdate
    from nexus_pharmacy.api.security import assert_warehouse_access, log_audit_event

    _assert_transfer_role()
    assert_warehouse_access(warehouse, company)
    _check_supplier(supplier)
    raw = json.loads(items_json) if isinstance(items_json, str) else items_json
    clean = _lines([{**r, "qty": r.get("qty") or r.get("suggested_qty")} for r in raw or []])
    schedule_date = add_days(nowdate(), 3)
    po = frappe.get_doc(
        {
            "doctype": "Purchase Order",
            "company": company,
            "supplier": supplier,
            "schedule_date": schedule_date,
            "set_warehouse": warehouse,
            "items": [
                {
                    "item_code": r["item_code"],
                    "qty": r["qty"],
                    "warehouse": warehouse,
                    "schedule_date": schedule_date,
                }
                for r in clean
            ],
        }
    )
    po.insert(ignore_permissions=True)
    log_audit_event(
        action="suggested_po_created",
        reference_doctype="Purchase Order",
        reference_name=po.name or "",
        after_data={"warehouse": warehouse, "supplier": supplier, "lines": len(clean)},
    )
    return {"purchase_order": po.name or "", "lines": len(clean)}


def check_low_stock_alerts(warehouse: str | None = None) -> dict:
    """Daily scheduler checking branch min/max Item Reorder levels and firing low_stock_alert notifications (STK-04)."""
    import frappe
    from nexus_pharmacy.api.notifications import send_role_notification

    warehouses = [warehouse] if warehouse else frappe.get_all(
        "Warehouse",
        filters={"is_group": 0, "disabled": 0},
        pluck="name",
    )
    alerted = 0
    for wh in warehouses:
        suggestions = _suggested_purchase_orders(wh)
        if not suggestions:
            continue
        top_items = ", ".join(f"{s['item_code']} ({s['current_stock']}/{s['min_level']})" for s in suggestions[:5])
        send_role_notification(
            event_type="low_stock_alert",
            subject=f"Low Stock Alert ({wh}): {len(suggestions)} item(s) below min level",
            message=f"Items below branch reorder level in {wh}: {top_items}",
            reference_doctype="Warehouse",
            reference_name=wh,
            company=str(frappe.db.get_value("Warehouse", wh, "company") or ""),
        )
        alerted += len(suggestions)
    return {"warehouses_checked": len(warehouses), "low_stock_items": alerted}


def create_near_expiry_supplier_return(
    company: str,
    warehouse: str,
    item_code: str,
    batch_no: str,
    qty: float,
    supplier: str | None = None,
) -> dict[str, Any]:
    """Create a Draft Return Purchase Receipt to send near-expiry stock back to its supplier (STK-09, PUR-05)."""
    import frappe
    from frappe.utils import add_days, getdate
    from nexus_pharmacy.api.security import assert_warehouse_access, log_audit_event
    from nexus_pharmacy.api.till_catalog import sellable_batches

    _assert_transfer_role()
    assert_warehouse_access(warehouse, company)
    qty = _lines([{"item_code": item_code, "qty": qty}])[0]["qty"]
    if not batch_no:
        frappe.throw("Choose the batch to send back.")
    _check_batch(item_code, batch_no)
    expiry = frappe.db.get_value("Batch", batch_no, "expiry_date")
    if not expiry or getdate(expiry) > getdate(add_days(getdate(), NEAR_EXPIRY_DAYS)):
        frappe.throw(f"Batch {batch_no} does not expire within {NEAR_EXPIRY_DAYS} days.")
    in_stock = sellable_batches(warehouse).get(batch_no, 0)
    if qty > in_stock:
        frappe.throw(f"Only {in_stock:g} of batch {batch_no} are in {warehouse}.")
    resolved_supplier = supplier or frappe.db.get_value("Batch", batch_no, "supplier") or frappe.db.get_value(
        "Item Default", {"parent": item_code, "company": company}, "default_supplier"
    )
    if not resolved_supplier:
        frappe.throw(f"No supplier found for item {item_code} / batch {batch_no}.")
    _check_supplier(str(resolved_supplier))

    pr = frappe.get_doc(
        {
            "doctype": "Purchase Receipt",
            "company": company,
            "supplier": resolved_supplier,
            "is_return": 1,
            "set_warehouse": warehouse,
            "items": [
                {
                    "item_code": item_code,
                    "qty": -abs(float(qty)),
                    "warehouse": warehouse,
                    "batch_no": batch_no,
                    "use_serial_batch_fields": 1,
                }
            ],
        }
    )
    pr.insert(ignore_permissions=True)
    log_audit_event(
        action="near_expiry_supplier_return_drafted",
        reference_doctype="Purchase Receipt",
        reference_name=pr.name or "",
        after_data={"item_code": item_code, "batch_no": batch_no, "qty": qty, "supplier": resolved_supplier},
    )
    return {"purchase_receipt": pr.name or "", "supplier": resolved_supplier, "status": "Draft"}


def apply_near_expiry_markdown(
    company: str,
    item_code: str,
    discount_pct: float,
    valid_days: int = 30,
) -> dict[str, Any]:
    """Create a time-bound promotional Pricing Rule markdown for near-expiry OTC/cosmetics (STK-09)."""
    import frappe
    from frappe.utils import add_days, nowdate
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, assert_company_access, log_audit_event, require_role

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    pct = float(discount_pct or 0)
    if not 1 <= pct <= 50:
        frappe.throw("Near-expiry markdown discount must be between 1% and 50%.")
    valid_days = int(valid_days)
    if not 1 <= valid_days <= MAX_MARKDOWN_DAYS:
        frappe.throw(f"A markdown can run for 1 to {MAX_MARKDOWN_DAYS} days.")
    item = frappe.db.get_value("Item", item_code, ["is_rx_only", "controlled_drug_schedule"], as_dict=True)
    if not item:
        frappe.throw(f"Item {item_code} was not found.")
    if item["is_rx_only"] or (item["controlled_drug_schedule"] or "None") != "None":
        frappe.throw("Regulated Rx-only medicines cannot be marked down via promotional Pricing Rules.")
    if not frappe.db.exists(
        "Batch",
        {"item": item_code, "disabled": 0, "batch_qty": [">", 0], "expiry_date": ["between", [nowdate(), add_days(nowdate(), NEAR_EXPIRY_DAYS)]]},
    ):
        frappe.throw(f"{item_code} has no stock that expires within {NEAR_EXPIRY_DAYS} days.")

    today = nowdate()
    rule = frappe.get_doc(
        {
            "doctype": "Pricing Rule",
            "title": f"Near-Expiry Markdown {item_code} ({pct:.0f}%)",
            "apply_on": "Item Code",
            "items": [{"item_code": item_code}],
            "selling": 1,
            "company": company,
            "rate_or_discount": "Discount Percentage",
            "discount_percentage": pct,
            "valid_from": today,
            "valid_upto": add_days(today, valid_days),
        }
    )
    rule.insert(ignore_permissions=True)
    log_audit_event(
        action="near_expiry_markdown_created",
        reference_doctype="Pricing Rule",
        reference_name=rule.name or "",
        after_data={"item_code": item_code, "discount_pct": pct, "valid_days": valid_days},
    )
    return {"pricing_rule": rule.name or "", "discount_pct": pct}


def compute_central_warehouse_allocation(
    branch_shortfalls: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Pure-Python central warehouse consolidation across multiple branches (BR-04)."""
    consolidated: dict[str, float] = {}
    allocations: list[dict[str, Any]] = []
    for branch, items in branch_shortfalls.items():
        for row in items:
            code = str(row["item_code"])
            qty = max(0.0, float(row.get("suggested_qty") or row.get("qty") or 0))
            if qty <= 0:
                continue
            consolidated[code] = round(consolidated.get(code, 0.0) + qty, 2)
            allocations.append({"branch": branch, "item_code": code, "qty": qty})
    return {
        "consolidated_po_lines": [{"item_code": k, "qty": v} for k, v in sorted(consolidated.items())],
        "branch_allocations": allocations,
    }


def create_consolidated_po_and_allocations(
    company: str,
    central_warehouse: str,
    supplier: str,
) -> dict[str, Any]:
    """Consolidate min/max shortfalls across all shop branches into one central Draft PO + draft allocations (BR-04)."""
    import frappe
    from frappe.utils import add_days, nowdate
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, assert_warehouse_access, log_audit_event, require_role

    require_role(MANAGEMENT_ROLES)
    assert_warehouse_access(central_warehouse, company)
    _check_supplier(supplier)
    shop_warehouses = frappe.get_all(
        "Warehouse",
        filters={"company": company, "is_group": 0, "disabled": 0, "name": ["!=", central_warehouse]},
        pluck="name",
    )
    shortfalls = {wh: _suggested_purchase_orders(wh) for wh in shop_warehouses}
    plan = compute_central_warehouse_allocation(shortfalls)
    if not plan["consolidated_po_lines"]:
        return {"purchase_order": None, "allocations": [], "message": "No branch shortfalls found."}

    sched = add_days(nowdate(), 3)
    po = frappe.get_doc(
        {
            "doctype": "Purchase Order",
            "company": company,
            "supplier": supplier,
            "schedule_date": sched,
            "items": [
                {"item_code": r["item_code"], "qty": r["qty"], "warehouse": central_warehouse, "schedule_date": sched}
                for r in plan["consolidated_po_lines"]
            ],
        }
    )
    po.insert(ignore_permissions=True)

    # Create one Draft Material Transfer per branch for allocation once central stock arrives
    by_branch: dict[str, list[dict[str, Any]]] = {}
    for a in plan["branch_allocations"]:
        by_branch.setdefault(a["branch"], []).append(a)
    draft_transfers = []
    for branch, lines in by_branch.items():
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Transfer",
                "company": company,
                "from_warehouse": central_warehouse,
                "to_warehouse": branch,
                "items": [{"item_code": l["item_code"], "qty": l["qty"], "s_warehouse": central_warehouse, "t_warehouse": branch} for l in lines],
            }
        )
        se.insert(ignore_permissions=True)
        draft_transfers.append({"branch": branch, "stock_entry": se.name or ""})

    log_audit_event(
        action="central_warehouse_consolidated_po",
        reference_doctype="Purchase Order",
        reference_name=po.name or "",
        after_data={"central_warehouse": central_warehouse, "branches": len(draft_transfers)},
    )
    return {"purchase_order": po.name or "", "allocations": draft_transfers}


def match_order_lines(ordered: list[dict], scanned: list[dict]) -> list[tuple[dict, dict]]:
    """Pair each scanned line with a line of the order that still has room. Raises ValueError for anything not ordered."""
    left = [{**o, "open": max(0.0, o["qty"] - o["received_qty"])} for o in ordered]
    out = []
    for line in scanned:
        bonus = float(line.get("bonus_qty") or 0)
        rows = [o for o in left if o["item_code"] == line["item_code"]]
        if not rows:
            raise ValueError(f"{line['item_code']} is not on this order.")
        row = next((o for o in rows if o["open"] >= line["qty"] - 0.0001 and o["bonus_left"] >= bonus - 0.0001), None)
        if not math.isfinite(bonus) or bonus < 0:
            raise ValueError(f"{line['item_code']}: invalid bonus quantity.")
        if not row:
            raise ValueError(f"{line['item_code']}: more than was ordered (or more bonus units than agreed).")
        row["open"] -= line["qty"]
        row["bonus_left"] -= bonus
        out.append((row, line))
    return out


def _receive_batch(item_code: str, batch_no: str, expiry: str) -> None:
    """Use the scanned batch, or create it. A batch that exists must be this item's, with the same expiry date."""
    import frappe
    from frappe.utils import getdate

    if not batch_no:
        _check_batch(item_code, None)
        return
    known = frappe.db.get_value("Batch", batch_no, ["item", "expiry_date"], as_dict=True)
    expires = getdate(expiry) if expiry else (known or {}).get("expiry_date")
    if not expires or getdate(expires) <= getdate():
        frappe.throw(f"Batch {batch_no} of {item_code} has expired or has no expiry date.")
    if not known:
        frappe.get_doc(
            {"doctype": "Batch", "batch_id": batch_no, "item": item_code, "expiry_date": expires}
        ).insert(ignore_permissions=True)
    elif known["item"] != item_code:
        frappe.throw(f"Batch {batch_no} does not belong to {item_code}.")
    elif known["expiry_date"] and getdate(known["expiry_date"]) != getdate(expires):
        frappe.throw(f"Batch {batch_no} is on file with expiry date {known['expiry_date']}, not {expiry}.")


def receive_purchase_order_scan(
    po_name: str,
    warehouse: str,
    scanned_lines_json: str | list[dict],
    create_draft_invoice: bool = False,
) -> dict[str, Any]:
    """Create & submit a Purchase Receipt against a PO from scanned GS1 packs with batch, expiry & bonus qty (PUR-03)."""
    import frappe

    from nexus_pharmacy.api.security import as_bool, assert_warehouse_access, log_audit_event

    _assert_transfer_role()
    # Locked, so the same delivery can't be booked in twice at the same moment.
    po = frappe.get_doc("Purchase Order", po_name, for_update=True)
    assert_warehouse_access(warehouse, str(po.get("company")))
    if po.docstatus != 1 or po.get("status") in ("Closed", "On Hold", "Cancelled", "Completed"):
        frappe.throw(f"Purchase Order {po_name} is not open for receiving.")
    scanned = _lines(scanned_lines_json, "pack")
    bonus_done = dict(
        frappe.db.sql(
            """SELECT purchase_order_item, SUM(bonus_qty) FROM `tabPurchase Receipt Item`
            WHERE purchase_order = %s AND docstatus = 1 GROUP BY purchase_order_item""",
            po.name,
        )
    )
    ordered = [
        {
            "name": r.name, "item_code": r.item_code, "qty": float(r.qty or 0), "received_qty": float(r.received_qty or 0),
            "rate": float(r.rate or 0), "uom": r.uom, "conversion_factor": r.conversion_factor,
            "bonus_left": max(0.0, float(r.get("bonus_qty") or 0) - float(bonus_done.get(r.name) or 0)),
        }
        for r in cast(list[Any], po.get("items") or [])
    ]
    pairs: list[tuple[dict, dict]] = []
    try:
        pairs = match_order_lines(ordered, scanned)
    except (ValueError, TypeError) as exc:
        frappe.throw(str(exc))

    pr_items = []
    for row, line in pairs:
        code = line["item_code"]
        batch_no = str(line.get("batch_no") or "").strip()
        _receive_batch(code, batch_no, str(line.get("expiry_date") or "").strip())
        pr_items.append(
            {
                "item_code": code,
                "qty": line["qty"],
                "bonus_qty": float(line.get("bonus_qty") or 0),
                "uom": row["uom"],
                "conversion_factor": row["conversion_factor"],
                "rate": row["rate"],
                "warehouse": warehouse,
                "batch_no": batch_no or None,
                "use_serial_batch_fields": 1 if batch_no else 0,
                "serial_no": str(line.get("serial_no") or ""),
                "purchase_order": po.name,
                "purchase_order_item": row["name"],
            }
        )

    pr = frappe.get_doc(
        {
            "doctype": "Purchase Receipt",
            "company": po.get("company"),
            "supplier": po.get("supplier"),
            "set_warehouse": warehouse,
            "items": pr_items,
        }
    )
    pr.insert(ignore_permissions=True)
    pr.submit()

    pi_name = None
    if as_bool(create_draft_invoice):
        from erpnext.stock.doctype.purchase_receipt.purchase_receipt import make_purchase_invoice

        pi = make_purchase_invoice(pr.name)  # ERPNext's own: links each line, so nothing is invoiced twice
        pi.insert(ignore_permissions=True)
        pi_name = pi.name

    log_audit_event(
        action="purchase_order_received", reference_doctype="Purchase Receipt", reference_name=pr.name or "",
        after_data={"purchase_order": po.name, "lines": len(pr_items), "purchase_invoice": pi_name},
    )
    return {"purchase_receipt": pr.name or "", "purchase_invoice": pi_name}


def create_supplier_credit_note(
    company: str,
    supplier: str,
    items_json: str | list[dict],
    return_against_invoice: str | None = None,
    reason: str = "Expired / Damaged Return",
) -> dict[str, Any]:
    """Create a Draft Supplier Debit/Credit Note (Purchase Invoice is_return=1) for supplier returns (PUR-05)."""
    import frappe
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, assert_company_access, log_audit_event, require_role

    require_role(MANAGEMENT_ROLES + ("Pharmacy Accountant", "Pharmacy Inventory Manager"))
    assert_company_access(company)
    _check_supplier(supplier)
    items = _lines(items_json)
    paid: dict[str, float] = {}
    if return_against_invoice:
        bought = frappe.db.get_value(
            "Purchase Invoice", return_against_invoice, ["company", "supplier", "docstatus", "is_return"], as_dict=True
        )
        if not bought or bought["company"] != company or bought["supplier"] != supplier or bought["docstatus"] != 1 or bought["is_return"]:
            frappe.throw(f"Purchase Invoice {return_against_invoice} is not a submitted invoice of this supplier.")
        for r in frappe.get_all("Purchase Invoice Item", filters={"parent": return_against_invoice}, fields=["item_code", "rate"]):
            paid[r["item_code"]] = max(paid.get(r["item_code"], 0), float(r["rate"] or 0))
    for i in items:
        rate = float(i.get("rate") or 0)
        if not math.isfinite(rate) or rate < 0:
            frappe.throw(f"{i['item_code']}: invalid rate.")
        if return_against_invoice and rate > paid.get(i["item_code"], -1) + 0.01:
            frappe.throw(f"{i['item_code']}: not on {return_against_invoice}, or the rate is higher than what was paid.")
    pi = frappe.get_doc(
        {
            "doctype": "Purchase Invoice",
            "company": company,
            "supplier": supplier,
            "is_return": 1,
            "return_against": return_against_invoice,
            "remarks": reason,
            "items": [
                {
                    "item_code": str(i["item_code"]),
                    "qty": -i["qty"],
                    "rate": float(i.get("rate") or 0),
                }
                for i in items
            ],
        }
    )
    pi.insert(ignore_permissions=True)
    log_audit_event(
        action="supplier_credit_note_drafted",
        reference_doctype="Purchase Invoice",
        reference_name=pi.name or "",
        after_data={"supplier": supplier, "reason": reason, "lines": len(items)},
    )
    return {"purchase_invoice": pi.name or "", "supplier": supplier, "status": "Draft"}


def create_transfer_request(
    company: str,
    requesting_warehouse: str,
    source_warehouse: str,
    items_json: str | list[dict],
) -> dict[str, Any]:
    """Create a branch stock Transfer Request (Material Request of type Material Transfer) (BR-02)."""
    import frappe
    from frappe.utils import add_days, nowdate
    from nexus_pharmacy.api.security import assert_warehouse_access, log_audit_event

    _assert_transfer_role()
    items = _lines(items_json)
    assert_warehouse_access(requesting_warehouse, company)
    if source_warehouse == requesting_warehouse or frappe.db.get_value("Warehouse", source_warehouse, "company") != company:
        frappe.throw("Choose another branch of the same company to request from.")
    mr = frappe.get_doc(
        {
            "doctype": "Material Request",
            "company": company,
            "material_request_type": "Material Transfer",
            "set_from_warehouse": source_warehouse,
            "set_warehouse": requesting_warehouse,
            "schedule_date": add_days(nowdate(), 2),
            "items": [
                {
                    "item_code": str(i["item_code"]),
                    "qty": i["qty"],
                    "warehouse": requesting_warehouse,
                    "from_warehouse": source_warehouse,
                }
                for i in items
            ],
        }
    )
    mr.insert(ignore_permissions=True)
    log_audit_event(
        action="branch_transfer_requested",
        reference_doctype="Material Request",
        reference_name=mr.name or "",
        after_data={"from": source_warehouse, "to": requesting_warehouse, "lines": len(items)},
    )
    return {"material_request": mr.name or "", "status": "Draft"}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        create_branch_transfer_dispatch = frappe.whitelist(methods=["POST"])(create_branch_transfer_dispatch)
        receive_branch_transfer = frappe.whitelist(methods=["POST"])(receive_branch_transfer)
        list_incoming_transfers = frappe.whitelist(methods=["POST"])(list_incoming_transfers)
        get_suggested_purchase_orders = frappe.whitelist(methods=["POST"])(get_suggested_purchase_orders)
        create_purchase_order_from_suggestions = frappe.whitelist(methods=["POST"])(create_purchase_order_from_suggestions)

        create_near_expiry_supplier_return = frappe.whitelist(methods=["POST"])(create_near_expiry_supplier_return)
        apply_near_expiry_markdown = frappe.whitelist(methods=["POST"])(apply_near_expiry_markdown)
        create_consolidated_po_and_allocations = frappe.whitelist(methods=["POST"])(create_consolidated_po_and_allocations)
        receive_purchase_order_scan = frappe.whitelist(methods=["POST"])(receive_purchase_order_scan)
        create_supplier_credit_note = frappe.whitelist(methods=["POST"])(create_supplier_credit_note)
        create_transfer_request = frappe.whitelist(methods=["POST"])(create_transfer_request)
except ImportError:
    pass
