"""Drug Catalog APIs: Dynamic Alternatives (CAT-03), Regulated Price Alerts (CAT-04), Supplier Price Comparison (PUR-04)."""

from __future__ import annotations


def get_drug_alternatives(item_code: str, warehouse: str | None = None, sort_by: str = "stock") -> list[dict]:
    """Return items sharing exact active ingredients, strengths, and dosage form (CAT-03, POS-12)."""
    import frappe
    from nexus_pharmacy.api.security import STAFF_ROLES, STOCK_ROLES, assert_warehouse_access, has_permission_flag, require_role

    person = require_role(STAFF_ROLES + STOCK_ROLES)
    if warehouse:
        assert_warehouse_access(warehouse)
    sees_cost = person == "Administrator" or bool(set(frappe.get_roles(person)) & set(STOCK_ROLES)) or has_permission_flag(person, "cost.view")
    source = frappe.get_doc("Item", item_code)
    source_rows = source.get("active_ingredients") or []
    source_ingredients = sorted(
        (row.ingredient, float(row.strength or 0), (row.strength_uom or "").lower())
        for row in source_rows
    )
    if not source_ingredients:
        return []

    candidate_items = frappe.get_all(
        "Item",
        filters={
            "name": ["!=", item_code],
            "disabled": 0,
            "dosage_form": source.get("dosage_form"),
        },
        fields=[
            "name",
            "item_name",
            "brand_name_ar",
            "brand_name_en",
            "generic_scientific_name",
            "regulated_public_price",
            "standard_rate",
            "valuation_rate",
            "is_rx_only",
        ],
    )

    matches = []
    for cand in candidate_items:
        rows = frappe.get_all(
            "Item Active Ingredient",
            filters={"parent": cand["name"]},
            fields=["ingredient", "strength", "strength_uom"],
        )
        sig = sorted(
            (r["ingredient"], float(r["strength"] or 0), (r["strength_uom"] or "").lower())
            for r in rows
        )
        if sig != source_ingredients:
            continue

        qty = 0.0
        if warehouse:
            raw_qty = frappe.db.get_value(
                "Bin",
                {"item_code": cand["name"], "warehouse": warehouse},
                "actual_qty",
            )
            qty = float(raw_qty) if isinstance(raw_qty, (int, float, str)) else 0.0
        price = float(cand["regulated_public_price"] or cand["standard_rate"] or 0)
        cost = float(cand["valuation_rate"] or 0)
        margin = round(price - cost, 2)

        matches.append(
            {
                "item_code": cand["name"],
                "item_name": cand["item_name"],
                "brand_name_ar": cand["brand_name_ar"],
                "brand_name_en": cand["brand_name_en"],
                "generic_name": cand["generic_scientific_name"],
                "stock_qty": qty,
                "price": price,
                "margin": margin if sees_cost else None,
                "is_rx_only": cand["is_rx_only"],
            }
        )

    if sort_by == "price":
        matches.sort(key=lambda x: (x["price"], -x["stock_qty"]))
    elif sort_by == "margin" and sees_cost:
        matches.sort(key=lambda x: (-x["margin"], -x["stock_qty"]))
    else:
        matches.sort(key=lambda x: (-x["stock_qty"], x["price"]))

    return matches


def compare_supplier_prices(item_code: str) -> list[dict]:
    """Compare buying prices for an item across suppliers (PUR-04)."""
    import frappe
    from nexus_pharmacy.api.security import STOCK_ROLES, require_role

    require_role(STOCK_ROLES)
    return frappe.db.sql(
        """
        SELECT
            ip.supplier,
            ip.price_list,
            ip.price_list_rate,
            ip.currency,
            ip.valid_from,
            ip.valid_upto
        FROM `tabItem Price` ip
        WHERE ip.item_code = %s
          AND ip.buying = 1
        ORDER BY ip.price_list_rate ASC
        """,
        (item_code,),
        as_dict=True,
    )


def get_regulated_price_mismatches() -> list[dict]:
    """Return items whose active pack selling price differs from regulated_public_price (CAT-04).

    Item Price stores the per-stock-unit (strip/unit) rate, while regulated_public_price is the full pack price.
    """
    import frappe
    from nexus_pharmacy.api.security import STOCK_ROLES, require_role

    require_role(STOCK_ROLES)
    return frappe.db.sql(
        """
        SELECT
            i.name AS item_code,
            i.brand_name_en,
            i.brand_name_ar,
            i.regulated_public_price,
            ROUND(ip.price_list_rate * GREATEST(COALESCE(i.units_per_pack, 1), 1), 2) AS shelf_price,
            ROUND(
                (ip.price_list_rate * GREATEST(COALESCE(i.units_per_pack, 1), 1)) - i.regulated_public_price,
                2
            ) AS difference
        FROM `tabItem` i
        JOIN `tabItem Price` ip ON ip.item_code = i.name AND ip.selling = 1
        WHERE i.regulated_public_price > 0
          AND ABS(
                (ip.price_list_rate * GREATEST(COALESCE(i.units_per_pack, 1), 1)) - i.regulated_public_price
              ) > 0.01
        """,
        as_dict=True,
    )


def fix_regulated_price_mismatch(item_code: str, price_list: str = "Standard Selling") -> dict:
    """Align an item's selling Item Price to its regulated_public_price (per stock UOM)."""
    import frappe
    from frappe.utils import flt
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, log_audit_event, require_role

    require_role(MANAGEMENT_ROLES)
    if not frappe.db.get_value("Price List", price_list, "selling"):
        frappe.throw(f"{price_list} is not a selling price list.")
    row = frappe.db.get_value(
        "Item",
        item_code,
        ["regulated_public_price", "stock_uom", "units_per_pack"],
        as_dict=True,
    )
    if not isinstance(row, dict):
        frappe.throw(f"Item {item_code} not found.")
        return {}
    regulated = flt(str(row.get("regulated_public_price") or 0))
    if regulated <= 0:
        frappe.throw(f"Item {item_code} has no regulated_public_price set.")
        return {}
    per_pack = max(1, int(flt(str(row.get("units_per_pack") or 1)) or 1))
    unit_price = round(regulated / per_pack, 4)

    existing_ip = frappe.db.get_value(
        "Item Price",
        {"item_code": item_code, "price_list": price_list, "selling": 1, "uom": row.get("stock_uom"), "customer": ["is", "not set"], "batch_no": ["is", "not set"]},
        "name",
        order_by="valid_from desc",
    )
    if existing_ip:
        frappe.db.set_value("Item Price", str(existing_ip), "price_list_rate", unit_price)
    else:
        frappe.get_doc(
            {
                "doctype": "Item Price",
                "item_code": item_code,
                "price_list": price_list,
                "selling": 1,
                "uom": row.get("stock_uom"),
                "price_list_rate": unit_price,
            }
        ).insert(ignore_permissions=True)

    log_audit_event(
        action="regulated_price_mismatch_fixed",
        reference_doctype="Item",
        reference_name=item_code,
        after_data={"regulated_public_price": regulated, "unit_price": unit_price},
    )
    return {"item_code": item_code, "unit_price": unit_price}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_drug_alternatives = frappe.whitelist(methods=["POST"])(get_drug_alternatives)
        compare_supplier_prices = frappe.whitelist(methods=["POST"])(compare_supplier_prices)
        get_regulated_price_mismatches = frappe.whitelist(methods=["POST"])(get_regulated_price_mismatches)
        fix_regulated_price_mismatch = frappe.whitelist(methods=["POST"])(fix_regulated_price_mismatch)
except ImportError:
    pass
