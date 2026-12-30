"""Demo company matching the POS app's built-in catalogue, so its sales can sync. For local testing only.

Run: bench --site pharmacy.local execute nexus_pharmacy.setup.demo.create_demo_data
"""

COMPANY = "Demo Egypt Pharmacy"
ABBR = "DEP"
POS_PROFILE = "Main Branch POS"
SHOP = f"Main Branch - {ABBR}"
SYNC_USER = "till-sync@pharmacy.eg"
SYNC_ROLE = "Pharmacy Till Sync"
QUARANTINE = f"Quarantine - {ABBR}"

# code, name, Arabic name, generic, tax code, barcode, strips per pack, pack price, Rx-only, schedule, VAT?, batches
ITEMS = [
    ("EG-PANADOL-500", "Panadol Advance 500mg", "بانادول أدفانس 500 مجم", "Paracetamol 500mg", "EG-100001-PAN500", "06221234567890", 2, 54, 0, "None", False,
     [("PAN-NEAR-27", "2027-02-01", 6, 20.5), ("PAN-FRESH-28", "2028-06-30", 24, 20.5)]),
    ("EG-CETAL-500", "Cetal 500mg Tablets", "سيتال 500 مجم أقراص", "Paracetamol 500mg", "EG-100002-CET500", "06221234567891", 2, 30, 0, "None", False,
     [("CET-2711", "2027-11-30", 40, 10.5)]),
    ("EG-AUGMENTIN-1G", "Augmentin 1g Tablets", "أوجمنتين 1 جم أقراص", "Amoxicillin 875mg + Clavulanic Acid 125mg", "EG-100003-AUG1G", "06221234567892", 2, 138, 1, "None", False, []),
    ("EG-HIBIOTIC-1G", "Hibiotic 1g Tablets", "هاي بيوتك 1 جم أقراص", "Amoxicillin 875mg + Clavulanic Acid 125mg", "EG-100004-HIB1G", "06221234567893", 2, 108, 1, "None", False,
     [("HIB-2803", "2028-03-31", 18, 41)]),
    ("EG-CURAM-1G", "Curam 1g Tablets", "كيورام 1 جم أقراص", "Amoxicillin 875mg + Clavulanic Acid 125mg", "EG-100005-CUR1G", "06221234567894", 2, 118, 1, "None", False,
     [("CUR-2709", "2027-09-30", 12, 42)]),
    ("EG-NIGHTCALM-3MG", "Night Calm 3mg (Controlled)", "نايت كالم 3 مجم (جدول)", "Eszopiclone 3mg", "EG-100006-NCLM3", "06221234567895", 2, 45, 1, "Schedule 2 (Psychotropic)", False,
     [("NC-2712", "2027-12-31", 10, 16.5)]),
    ("EG-LAROCHE-SPF50", "La Roche-Posay Anthelios SPF50", "لاروش بوزيه واقي شمس SPF50", "Sunscreen Fluid 50ml", "EG-200001-LRP50", "3337875737562", 1, 890, 0, "None", True,
     [("LRP-2805", "2028-05-31", 8, 650)]),
]
PAYMENT_MODES = {
    "Cash": "Cash",
    "Card": "Bank",
    "Vodafone Cash": "Phone",
    "InstaPay": "Bank",
    "Customer Credit": "General",
    "Insurance Share": "General",
}


def _ensure(doctype, docname, /, **values):
    import frappe

    if frappe.db.exists(doctype, docname):
        return frappe.get_doc(doctype, docname)
    return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)


def create_demo_data():
    import frappe
    from frappe.desk.page.setup_wizard.setup_wizard import setup_complete
    from frappe.utils import nowdate

    from nexus_pharmacy.setup.install import enable_fefo_stock_settings, seed_default_master_records, sync_custom_fields

    if not frappe.db.exists("Company", COMPANY):
        year = nowdate()[:4]
        result = setup_complete(
            {
                "language": "English", "country": "Egypt", "timezone": "Africa/Cairo", "currency": "EGP",
                "company_name": COMPANY, "company_abbr": ABBR, "chart_of_accounts": "Standard",
                "fy_start_date": f"{year}-01-01", "fy_end_date": f"{year}-12-31", "setup_demo": 0,
            }
        )
        if (result or {}).get("status") != "ok":
            frappe.throw(f"ERPNext setup did not finish: {result}")
    # The setup wizard must run first: it creates the parent groups these records need.
    seed_default_master_records()
    sync_custom_fields()
    enable_fefo_stock_settings()

    parent = f"All Warehouses - {ABBR}"
    _ensure("Warehouse", QUARANTINE, warehouse_name="Quarantine", company=COMPANY, parent_warehouse=parent, pharmacy_location_type="Quarantine")
    _ensure("Warehouse", SHOP, warehouse_name="Main Branch", company=COMPANY, parent_warehouse=parent, pharmacy_location_type="Shop", quarantine_warehouse=QUARANTINE)

    for email, first, role, pin in (
        ("cashier1@pharmacy.eg", "Ahmed", "Pharmacy Cashier", "5713"),
        ("pharmacist@pharmacy.eg", "Dr. Sara", "Pharmacist", "4829"),
        ("owner@pharmacy.eg", "Mona (owner)", "Pharmacy Owner", "7264"),
    ):
        user = _ensure("User", email, email=email, first_name=first, send_welcome_email=0, roles=[{"role": role}])
        if not user.get("pos_pin_hash"):
            user.pos_pin_hash = pin  # demo only; hashed when saved
            user.save(ignore_permissions=True)

    for email, first in (("driver1@pharmacy.eg", "Tarek"), ("driver2@pharmacy.eg", "Mostafa")):
        _ensure("User", email, email=email, first_name=first, send_welcome_email=0, roles=[{"role": "Delivery Driver"}])
    if not frappe.db.get_value("Warehouse", SHOP, "delivery_fee"):
        frappe.db.set_value("Warehouse", SHOP, "delivery_fee", 25)

    # A second branch and a supplier, so transfers and purchasing can be tried.
    _ensure("Warehouse", f"Maadi Branch - {ABBR}", warehouse_name="Maadi Branch", company=COMPANY, parent_warehouse=parent, pharmacy_location_type="Shop", quarantine_warehouse=QUARANTINE)
    _ensure("Warehouse", f"In Transit - {ABBR}", warehouse_name="In Transit", company=COMPANY, parent_warehouse=parent, pharmacy_location_type="In-Transit", warehouse_type="Transit")
    _ensure("Supplier", "Demo Supplier", supplier_name="Demo Supplier", supplier_group=frappe.db.get_value("Supplier Group", {"is_group": 0}, "name"), mobile_no="0200000001")

    # ERPNext adds the next year only if it is running three days before the old one ends.
    for year in (int(nowdate()[:4]), int(nowdate()[:4]) + 1):
        if not frappe.db.exists("Fiscal Year", {"year_start_date": f"{year}-01-01"}):
            frappe.get_doc({"doctype": "Fiscal Year", "year": str(year), "year_start_date": f"{year}-01-01", "year_end_date": f"{year}-12-31"}).insert(ignore_permissions=True)

    # Everything can be tried, whatever the plan would include.
    frappe.db.set_value("Company", COMPANY, {"subscription_plan": "Enterprise", "ai_analytics_addon": 1})

    # Sample details so the receipt can be tried. The tax number is not a real one.
    if not frappe.db.get_value("Company", COMPANY, "tax_id"):
        frappe.db.set_value("Company", COMPANY, {
            "tax_id": "000-000-000", "trade_name_ar": "صيدلية نيكسوس (تجريبي)", "pharmacy_license_no": "DEMO-0000",
            "receipt_footer": "شكراً لزيارتكم / Thank you",
        })
        frappe.db.set_value("Warehouse", SHOP, {"address_line_1": "1 Demo Street", "city": "Cairo", "phone_no": "0200000000"})

    if not frappe.db.get_value("Warehouse", SHOP, "eta_branch_code"):
        frappe.db.set_value("Warehouse", SHOP, {"eta_branch_code": "0", "state": "Cairo", "building_number": "1", "address_line_1": "Demo Street"})
    if not frappe.db.get_value("Company", COMPANY, "eta_activity_code"):
        frappe.db.set_value("Company", COMPANY, "eta_activity_code", "4772")
    if not frappe.db.get_value("Item", "DELIVERY-FEE", "egs_gs1_item_code"):
        frappe.db.set_value("Item", "DELIVERY-FEE", "egs_gs1_item_code", "EG-000000000-DELIVERY")

    group = "Individual" if frappe.db.exists("Customer Group", "Individual") else None
    for name in ("Mona Hassan", "Karim Adel"):
        _ensure("Customer", name, customer_name=name, customer_type="Individual", customer_group=group, territory="All Territories")

    vat = _ensure("Account", f"VAT 14% - {ABBR}", account_name="VAT 14%", company=COMPANY, account_type="Tax",
                  parent_account=f"Duties and Taxes - {ABBR}", tax_rate=14).name
    # ERPNext only lets a payment mode use a Bank, Cash or Receivable account, and Receivable needs a party.
    insurance = _ensure("Account", f"Insurance Clearing - {ABBR}", account_name="Insurance Clearing", company=COMPANY,
                        account_type="Bank", parent_account=f"Bank Accounts - {ABBR}").name
    credit = _ensure("Account", f"Customer Credit Clearing - {ABBR}", account_name="Customer Credit Clearing", company=COMPANY,
                     account_type="Bank", parent_account=f"Bank Accounts - {ABBR}").name
    cash = frappe.db.get_value("Account", {"company": COMPANY, "account_type": "Cash", "is_group": 0}, "name")
    # Medicines are VAT free; only items carrying the 14% template are taxed.
    tax_table = [{"charge_type": "On Net Total", "account_head": vat, "description": "VAT", "rate": 0}]
    sales_tax = _ensure("Sales Taxes and Charges Template", f"Pharmacy VAT - {ABBR}", title="Pharmacy VAT", company=COMPANY, taxes=tax_table).name
    item_tax = _ensure("Item Tax Template", f"Cosmetics VAT 14% - {ABBR}", title="Cosmetics VAT 14%", company=COMPANY,
                       taxes=[{"tax_type": vat, "tax_rate": 14}]).name

    for mode, mode_type in PAYMENT_MODES.items():
        doc = _ensure("Mode of Payment", mode, mode_of_payment=mode, type=mode_type, enabled=1)
        if not any(a.company == COMPANY for a in doc.accounts):
            account = {"Insurance Share": insurance, "Customer Credit": credit}.get(mode, cash)
            doc.append("accounts", {"company": COMPANY, "default_account": account})
            doc.save(ignore_permissions=True)

    stock_rows = []
    for code, name, name_ar, generic, tax_code, barcode, per_pack, price, rx, schedule, taxed, batches in ITEMS:
        if frappe.db.exists("Item", code):
            continue
        frappe.get_doc(
            {
                "doctype": "Item", "item_code": code, "item_name": name, "item_group": "Pharmaceuticals", "stock_uom": "Nos",
                "has_batch_no": 1, "has_expiry_date": 1, "is_stock_item": 1,
                "brand_name_en": name, "brand_name_ar": name_ar, "generic_scientific_name": generic, "egs_gs1_item_code": tax_code,
                "regulated_public_price": price, "is_rx_only": rx, "controlled_drug_schedule": schedule,
                "pack_size_description": f"{per_pack} per pack",
                "barcodes": [{"barcode": barcode}],
                "taxes": [{"item_tax_template": item_tax}] if taxed else [],
            }
        ).insert(ignore_permissions=True)
        frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": "Standard Selling",
                        "price_list_rate": price / per_pack}).insert(ignore_permissions=True)
        for batch, expiry, qty, cost in batches:
            _ensure("Batch", batch, batch_id=batch, item=code, expiry_date=expiry)
            stock_rows.append({"item_code": code, "qty": qty, "t_warehouse": SHOP, "batch_no": batch,
                               "use_serial_batch_fields": 1, "basic_rate": cost})
    # Items created before these fields existed have them empty.
    for code, *_, per_pack, _price, _rx, _schedule, taxed, _batches in ITEMS:
        if not frappe.db.get_value("Item", code, "unit_label_en"):
            frappe.db.set_value("Item", code, {
                "units_per_pack": per_pack, "dosage_form": "Cosmetic" if taxed else "Tablet",
                "unit_label_ar": "عبوة" if per_pack == 1 else "شريط", "unit_label_en": "Pack" if per_pack == 1 else "Strip",
            })
    if stock_rows:
        entry = frappe.get_doc({"doctype": "Stock Entry", "stock_entry_type": "Material Receipt", "company": COMPANY, "items": stock_rows,
                                # Opening stock follows the same rule as any adjustment: a reason and an approver.
                                "adjustment_reason_code": "Cycle Count Variance", "approved_by_pin_user": frappe.session.user})
        entry.insert(ignore_permissions=True)
        entry.submit()

    _ensure(
        "POS Profile", POS_PROFILE, name=POS_PROFILE, company=COMPANY, warehouse=SHOP, currency="EGP",
        selling_price_list="Standard Selling", customer="Walk-in Customer", taxes_and_charges=sales_tax,
        disable_rounded_total=1,  # the till charges the exact piastres
        cost_center=f"Main - {ABBR}", write_off_account=f"Write Off - {ABBR}", write_off_cost_center=f"Main - {ABBR}",
        payments=[{"mode_of_payment": m, "default": int(m == "Cash")} for m in PAYMENT_MODES],
    )
    for device in ("POS-EG-CAIRO-01", "KIOSK-EG-CAIRO-01"):
        _ensure("POS Device Registry", device, device_code=device, company=COMPANY, branch_warehouse=SHOP, pos_profile=POS_PROFILE)
        if not frappe.db.get_value("POS Device Registry", device, "eta_pos_serial"):
            frappe.db.set_value("POS Device Registry", device, "eta_pos_serial", f"DEMO-{device}")
    if not frappe.db.count("Delivery Order"):
        for channel, customer, phone, address, lines in (
            ("WhatsApp", "Mona Hassan", "01012345678", "Ismailia, Al-Sheikh Zayed, Bldg 14", [("EG-HIBIOTIC-1G", 2), ("EG-PANADOL-500", 2)]),
            ("Customer App", "Karim Adel", "01198765432", "Nasr City, Abbas El Akkad, Flat 8", [("EG-LAROCHE-SPF50", 1)]),
        ):
            frappe.get_doc({"doctype": "Delivery Order", "company": COMPANY, "channel": channel, "customer": customer,
                            "contact_phone": phone, "delivery_address": address, "branch_warehouse": SHOP, "delivery_fee": 25,
                            "items": [{"item_code": c, "qty": q} for c, q in lines]}).insert(ignore_permissions=True)
    # Account the till's web server uses to send sales. It has no password, only an API key.
    if not frappe.db.exists("Role", SYNC_ROLE):
        frappe.get_doc({"doctype": "Role", "role_name": SYNC_ROLE, "desk_access": 0}).insert(ignore_permissions=True)
    # Sales Manager is the ERPNext role that may open and close point-of-sale sessions.
    sync_user = _ensure("User", SYNC_USER, email=SYNC_USER, first_name="Till sync", send_welcome_email=0)
    sync_user.set("roles", [{"role": r} for r in (SYNC_ROLE, "Sales Manager", "Sales User", "Accounts User", "Stock User")])
    sync_user.save(ignore_permissions=True)
    frappe.db.commit()
    return "Demo data ready"


def create_sync_token():
    """New key for the till's web server, as key:secret. Replaces any earlier one."""
    import frappe

    user = frappe.get_doc("User", SYNC_USER)
    secret = frappe.generate_hash(length=32)
    user.api_key = user.api_key or frappe.generate_hash(length=15)
    user.api_secret = secret
    user.save(ignore_permissions=True)
    frappe.db.commit()
    return f"{user.api_key}:{secret}"
