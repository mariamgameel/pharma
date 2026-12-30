from __future__ import annotations

from nexus_pharmacy.api.catalog import get_regulated_price_mismatches


def execute(filters=None):
    columns = [
        {"fieldname": "item_code", "label": "Item", "fieldtype": "Link", "options": "Item", "width": 160},
        {"fieldname": "brand_name_en", "label": "Brand (EN)", "fieldtype": "Data", "width": 200},
        {"fieldname": "brand_name_ar", "label": "Brand (AR)", "fieldtype": "Data", "width": 180},
        {"fieldname": "regulated_public_price", "label": "Regulated Price", "fieldtype": "Currency", "width": 130},
        {"fieldname": "shelf_price", "label": "Active Shelf Price", "fieldtype": "Currency", "width": 130},
        {"fieldname": "difference", "label": "Difference", "fieldtype": "Currency", "width": 120},
    ]
    data = get_regulated_price_mismatches()
    return columns, data
