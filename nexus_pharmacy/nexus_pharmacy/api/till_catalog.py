"""Items, prices and stock for the till, and the stock and price changes approved on it."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date

from nexus_pharmacy.api.security import assert_valid_pin_approval, flag_unproven, log_audit_event, till_approval, verify_second_user_pin


def ingredient_signature(item_code: str, dosage_form: str | None, ingredients: list[tuple], generic: str | None) -> str:
    """Equal only for medicines that are truly interchangeable: same ingredients, strengths and form (CAT-03).

    The till lets one replace the other on a prescription, so anything incomplete matches nothing else.
    """
    form = (dosage_form or "").strip().lower()
    if form and ingredients and all(name and float(strength or 0) > 0 and uom for name, strength, uom in ingredients):
        parts = sorted(f"{name.strip().lower()}:{float(strength):g}{uom.strip().lower()}" for name, strength, uom in ingredients)
        return "+".join(parts) + f":{form}"
    text = " ".join((generic or "").lower().split())
    if form and not ingredients and any(c.isdigit() for c in text):
        return f"{text}:{form}"
    return f"item:{item_code}"


def pick_price(rows: list[dict], stock_uom: str, uom_factors: dict[str, float], today: date) -> float | None:
    """Price of one stock unit that applies today; the newest start date wins."""
    valid = [
        r
        for r in rows
        if (not r.get("valid_from") or r["valid_from"] <= today)
        and (not r.get("valid_upto") or r["valid_upto"] >= today)
        and float(r.get("price_list_rate") or 0) > 0
        and ((r.get("uom") or stock_uom) == stock_uom or uom_factors.get(r["uom"]))
    ]
    if not valid:
        return None
    best = max(valid, key=lambda r: (r.get("valid_from") or date.min, (r.get("uom") or stock_uom) == stock_uom))
    uom = best.get("uom") or stock_uom
    return float(best["price_list_rate"]) / (1 if uom == stock_uom else float(uom_factors[uom]))


def sellable_batches(warehouse: str) -> dict[str, float]:
    """Units per batch in the warehouse, less point-of-sale invoices whose stock is only posted at shift close."""
    import frappe
    from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import get_available_batches

    stock = {b.batch_no: float(b.qty or 0) for b in get_available_batches(frappe._dict(warehouse=warehouse, for_stock_levels=1))}
    sold = frappe.db.sql(
        """
        SELECT COALESCE(sbe.batch_no, pii.batch_no), SUM(COALESCE(-sbe.qty, pii.stock_qty))
        FROM `tabPOS Invoice` pi
        JOIN `tabPOS Invoice Item` pii ON pii.parent = pi.name
        LEFT JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = pii.serial_and_batch_bundle
        WHERE pi.docstatus = 1 AND COALESCE(pi.consolidated_invoice, '') = '' AND pii.warehouse = %s
        GROUP BY 1
        """,
        warehouse,
    )
    for batch, qty in sold:
        if batch:
            stock[batch] = stock.get(batch, 0) - float(qty or 0)
    return stock


def get_till_catalog(pos_profile: str, known_version: str | None = None) -> dict:
    """Everything the till sells from this POS profile's warehouse and price list."""
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.security import APPROVER_ROLES, TILL_CALLERS, acting_user, assert_pos_profile, has_permission_flag

    frappe.only_for(list(TILL_CALLERS))
    assert_pos_profile(pos_profile)
    profile = frappe.db.get_value("POS Profile", pos_profile, ["warehouse", "selling_price_list"], as_dict=True)
    # Costs go only to a till where someone who may see them is signed in, so they never stay on a cashier's till.
    person = acting_user()
    sees_cost = bool(person) and (bool(set(frappe.get_roles(person)) & APPROVER_ROLES) or has_permission_flag(str(person), "cost.view"))

    def grouped(rows, key):
        out: dict = {}
        for r in rows:
            out.setdefault(r[key], []).append(r)
        return out

    child = {"parenttype": "Item"}
    items = frappe.get_all(
        "Item",
        filters={"disabled": 0, "is_sales_item": 1, "is_stock_item": 1, "has_variants": 0},
        fields=["name", "item_name", "stock_uom", "has_batch_no", "brand_name_ar", "brand_name_en", "generic_scientific_name",
                "dosage_form", "shelf_location", "egs_gs1_item_code", "is_rx_only", "controlled_drug_schedule", "units_per_pack",
                "unit_label_ar", "unit_label_en"],
        order_by="name",
    )
    prices = grouped(
        frappe.get_all(
            "Item Price",
            filters={"price_list": profile.selling_price_list, "selling": 1, "customer": ["is", "not set"], "batch_no": ["is", "not set"]},
            fields=["item_code", "uom", "price_list_rate", "valid_from", "valid_upto"],
        ),
        "item_code",
    )
    factors = grouped(frappe.get_all("UOM Conversion Detail", child, ["parent", "uom", "conversion_factor"]), "parent")
    barcodes = grouped(frappe.get_all("Item Barcode", child, ["parent", "barcode"], order_by="idx"), "parent")
    ingredients = grouped(frappe.get_all("Item Active Ingredient", child, ["parent", "ingredient", "strength", "strength_uom"]), "parent")
    batches = grouped(frappe.get_all("Batch", {"disabled": 0}, ["name", "item", "expiry_date"], order_by="expiry_date, name"), "item")
    cost = dict(frappe.get_all("Bin", {"warehouse": profile.warehouse}, ["item_code", "valuation_rate"], as_list=True))
    vat = dict(
        frappe.db.sql(
            """
            SELECT it.parent, SUM(d.tax_rate)
            FROM `tabItem Tax` it JOIN `tabItem Tax Template Detail` d ON d.parent = it.item_tax_template
            WHERE it.parenttype = 'Item' AND it.idx = 1 GROUP BY it.parent
            """
        )
    )
    stock = sellable_batches(profile.warehouse)
    today = getdate()

    out, skipped = [], []
    for i in items:
        rate = pick_price(
            prices.get(i.name, []), i.stock_uom, {f.uom: float(f.conversion_factor or 0) for f in factors.get(i.name, [])}, today
        )
        # The till sells by batch and expiry date, so it can't handle anything without them.
        reason = "no_batch_tracking" if not i.has_batch_no else "no_price" if rate is None else None
        if reason:
            skipped.append({"item_code": i.name, "name": i.brand_name_en or i.item_name, "reason": reason})
            continue
        per_pack = max(1, int(i.units_per_pack or 1))
        out.append(
            {
                "item_code": i.name,
                "name_ar": i.brand_name_ar or i.item_name,
                "name_en": i.brand_name_en or i.item_name,
                "generic": i.generic_scientific_name or "",
                "signature": ingredient_signature(
                    i.name,
                    i.dosage_form,
                    [(g.ingredient, g.strength, g.strength_uom) for g in ingredients.get(i.name, [])],
                    i.generic_scientific_name,
                ),
                "dosage_form": i.dosage_form or "",
                "shelf": i.get("shelf_location") or "",
                "gtin": barcodes[i.name][0].barcode if i.name in barcodes else "",
                "egs_code": i.egs_gs1_item_code or "",
                "pack_price": round(rate * per_pack, 2),
                "units_per_pack": per_pack,
                "unit_ar": i.unit_label_ar or "وحدة",
                "unit_en": i.unit_label_en or "Unit",
                "unit_cost": float(cost.get(i.name) or 0) if sees_cost else 0,
                "vat_rate": float(vat.get(i.name) or 0) / 100,
                "is_rx_only": bool(i.is_rx_only),
                "schedule": i.controlled_drug_schedule or "None",
                "batches": [
                    {"batch_no": b.name, "expiry": str(b.expiry_date), "qty": max(0, int(stock[b.name]))}
                    for b in batches.get(i.name, [])
                    # Sold-out batches stay listed until they expire, so a count or a released return can refill them.
                    if b.expiry_date and b.name in stock and (stock[b.name] >= 1 or b.expiry_date >= today)
                ],
            }
        )

    version = hashlib.sha256(json.dumps([out, skipped], sort_keys=True).encode()).hexdigest()[:16]
    if version == known_version:
        return {"version": version, "unchanged": True}
    return {"version": version, "items": out, "skipped": skipped}


def sync_stock_change(payload_json: str | dict) -> dict:
    """Post a stock count or quarantine decision approved on the till. Sending the same one again changes nothing."""
    import frappe
    from nexus_pharmacy.api.security import TILL_CALLERS, assert_company_access

    frappe.only_for(list(TILL_CALLERS))
    p = json.loads(payload_json) if isinstance(payload_json, str) else payload_json
    assert_company_access(p.get("company"))
    approved = {
        "type": p.get("kind"), "id": p.get("change_id"), "return_id": p.get("return_id"),
        "lines": [[line.get(k) for k in ("item_code", "batch_no", "delta")] for line in p.get("lines", [])],
    }
    with till_approval(p.get("approved_by"), p.get("approval"), approved, require_proof=True) as approval:
        result = _post_stock_change(p)
    if result["status"] == "synced":
        flag_unproven(approval, p["change_id"], "Stock Entry", (result["entries"] or [""])[0], p)
    return result


def _post_stock_change(p: dict) -> dict:
    import frappe
    from nexus_pharmacy.api.pos import move_quarantine_stock
    from nexus_pharmacy.api.security import assert_pos_profile

    change_id, kind, approver = p.get("change_id"), p.get("kind"), p.get("approved_by")
    if not change_id or kind not in ("count", "release", "dispose"):
        frappe.throw("Unknown stock change.")
    assert_valid_pin_approval(approver, "stock_adjustment")
    warehouse = assert_pos_profile(p.get("pos_profile"), p["company"])

    if kind != "count":
        ref = p.get("return_id")
        name = frappe.db.get_value("POS Invoice", {"offline_client_id": ref, "is_return": 1, "company": p["company"], "docstatus": 1}, "name")
        inv = frappe.get_doc("POS Invoice", name, for_update=True) if name else None
        if inv and inv.get("quarantine_released_by"):
            return {"status": "duplicate_ignored"}
        # The goods reach the quarantine warehouse only when the return's shift is closed.
        if not inv or not inv.consolidated_invoice:
            return {"status": "waiting"}
        entry = move_quarantine_stock(inv, warehouse, kind, approver)
        return {"status": "synced", "entries": [entry]}

    if frappe.db.exists("Stock Entry", {"till_change_id": ["in", [f"{change_id}:in", f"{change_id}:out"]]}):
        return {"status": "duplicate_ignored"}
    if any(not math.isfinite(float(line["delta"])) or abs(float(line["delta"])) > 1_000_000 for line in p.get("lines", [])):
        frappe.throw("The count has an impossible quantity.")
    entries = []
    for side, entry_type, target in (("in", "Material Receipt", "t_warehouse"), ("out", "Material Issue", "s_warehouse")):
        rows = []
        for line in p.get("lines", []):
            delta = float(line["delta"])
            if (delta > 0) != (side == "in") or not delta:
                continue
            row = {"item_code": line["item_code"], "batch_no": line["batch_no"], "use_serial_batch_fields": 1, "qty": abs(delta), target: warehouse}
            if side == "in":
                rate = float(frappe.db.get_value("Bin", {"item_code": line["item_code"], "warehouse": warehouse}, "valuation_rate") or 0)
                row.update({"basic_rate": rate, "set_basic_rate_manually": 1, "allow_zero_valuation_rate": int(not rate)})
            rows.append(row)
        if not rows:
            continue
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry", "stock_entry_type": entry_type, "company": p["company"], "items": rows,
                "adjustment_reason_code": "Cycle Count Variance", "approved_by_pin_user": approver,
                "till_change_id": f"{change_id}:{side}",
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        entries.append(se.name)
    log_audit_event(
        action="till_stock_count_posted", reference_doctype="Stock Entry", reference_name=entries[0] if entries else "",
        after_data={"change_id": change_id, "approved_by": approver, "entries": entries},
    )
    return {"status": "synced", "entries": entries}


def apply_till_prices(company: str, rows: str | list, approver_user: str, pin: str) -> dict:
    """Official price list approved on the till. The PIN is checked here because this changes prices for every till."""
    import frappe
    from nexus_pharmacy.api.catalog_import import MAX_ROWS, _apply_price_update_batch
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, TILL_CALLERS, assert_company_access

    frappe.only_for(list(TILL_CALLERS))
    assert_company_access(company)
    assert_company_access(company, approver_user)
    rows = json.loads(rows) if isinstance(rows, str) else rows
    if not rows or len(rows) > MAX_ROWS:
        frappe.throw(f"A price list needs between 1 and {MAX_ROWS} rows.")
    if not set(frappe.get_roles(approver_user)) & set(MANAGEMENT_ROLES):
        frappe.throw("Only a Branch Manager or the Owner can approve new prices.")
    verify_second_user_pin(approver_user, pin, "price_update")
    clean = []
    for r in rows:
        code, price = str(r.get("item_code") or "").strip(), float(r.get("price") or 0)
        if not code or not 0 < price < 10_000_000:
            frappe.throw(f"Invalid price row: {code or '(no code)'}")
        name = str(r.get("name") or code).strip()
        clean.append(
            {
                "item_code": code, "brand_name_en": name, "brand_name_ar": name, "generic_name": "", "dosage_form": "",
                "pack_size": "", "gtin": str(r.get("gtin") or ""), "egs_code": "", "registration_no": "", "regulated_price": price,
                "vat_rate": 0, "is_rx_only": r.get("is_rx_only") is not False, "controlled_schedule": "None",
                "storage_condition": "Room Temperature (15-25C)",
            }
        )
    batch = frappe.get_doc(
        {
            "doctype": "Price Update Import Batch", "company": company, "source_name": f"Till, approved by {approver_user}",
            "status": "Previewed", "total_rows": len(clean), "price_changes_detected": len(clean),
            "preview_json": json.dumps({"rows": clean}),
        }
    ).insert(ignore_permissions=True)
    return _apply_price_update_batch(str(batch.name))


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_till_catalog = frappe.whitelist(methods=["POST"])(get_till_catalog)
        sync_stock_change = frappe.whitelist(methods=["POST"])(sync_stock_change)
        apply_till_prices = frappe.whitelist(methods=["POST"])(apply_till_prices)
except ImportError:
    pass
