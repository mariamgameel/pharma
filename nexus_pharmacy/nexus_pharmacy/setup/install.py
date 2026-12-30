"""Installation and migration setup for nexus_pharmacy (All 9 Roles, Seed Master Data & FEFO)."""

from nexus_pharmacy.api.delivery import DELIVERY_FEE_ITEM
from nexus_pharmacy.setup.custom_fields import CUSTOM_FIELDS

DEFAULT_PHARMACY_ROLES = [
    "Pharmacy Owner",
    "Branch Manager",
    "Pharmacist",
    "Pharmacy Cashier",
    "Pharmacy Inventory Manager",
    "Pharmacy Accountant",
    "Insurance Officer",
    "Delivery Driver",
    "Nexus Support Super Admin",
    "Pharmacy Till Sync",
]


def after_install():
    create_default_roles()
    sync_custom_fields()
    seed_default_master_records()
    enable_fefo_stock_settings()


def create_default_roles():
    import frappe

    for role_name in DEFAULT_PHARMACY_ROLES:
        if not frappe.db.exists("Role", role_name):
            doc = frappe.get_doc({"doctype": "Role", "role_name": role_name, "desk_access": 1})
            doc.insert(ignore_permissions=True)


def sync_custom_fields():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    create_custom_fields(CUSTOM_FIELDS, update=True)


def seed_default_master_records(args=None):
    """Seed Item Group 'Pharmaceuticals' and 'Walk-in Customer'.

    ERPNext creates the parent groups in its setup wizard, after this app is installed, so this also runs
    from the setup_wizard_complete hook and skips whatever cannot be created yet.
    """
    import frappe

    # Jobs are stamped in the install timezone (India). After the wizard switches to Cairo they look hours
    # in the future and nothing, tax receipts included, would be sent until then.
    now = frappe.utils.now()
    for job in frappe.get_all("Scheduled Job Type", filters={"creation": [">", now]}, pluck="name"):
        frappe.db.set_value("Scheduled Job Type", job, "creation", now, update_modified=False)

    # The till charges exact piastres. With rounding on, ERPNext refuses such sales as part-paid.
    defaults = frappe.get_single("Global Defaults")
    defaults.disable_rounded_total = 1
    defaults.save(ignore_permissions=True)

    if frappe.db.exists("Item Group", "All Item Groups") and not frappe.db.exists("Item Group", "Pharmaceuticals"):
        doc = frappe.get_doc(
            {
                "doctype": "Item Group",
                "item_group_name": "Pharmaceuticals",
                "parent_item_group": "All Item Groups",
                "is_group": 0,
            }
        )
        doc.insert(ignore_permissions=True)

    ensure_delivery_fee_item()

    if frappe.db.exists("Customer Group", "All Customer Groups") and not frappe.db.exists("Customer", "Walk-in Customer"):
        cust_group = "Individual" if frappe.db.exists("Customer Group", "Individual") else "All Customer Groups"
        territory = "All Territories" if frappe.db.exists("Territory", "All Territories") else None
        cust = frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": "Walk-in Customer",
                "customer_type": "Individual",
                "customer_group": cust_group,
                "territory": territory,
            }
        )
        cust.insert(ignore_permissions=True)


def ensure_delivery_fee_item():
    """Item the till uses to charge for delivery. Also runs after updates."""
    import frappe

    # A service, so it has no stock or batch. Add a tax template to it if delivery is taxed.
    if frappe.db.exists("Item Group", "All Item Groups") and not frappe.db.exists("Item", DELIVERY_FEE_ITEM):
        group = "Services" if frappe.db.exists("Item Group", "Services") else "Pharmaceuticals"
        frappe.get_doc(
            {
                "doctype": "Item", "item_code": DELIVERY_FEE_ITEM, "item_name": "Delivery fee", "item_group": group,
                "stock_uom": "Nos", "is_stock_item": 0, "is_purchase_item": 0,
                "brand_name_en": "Delivery fee", "brand_name_ar": "رسوم التوصيل",
            }
        ).insert(ignore_permissions=True)


def enable_fefo_stock_settings():
    """Set ERPNext Stock Settings to pick batches by Expiry (FEFO) per STK-02."""
    import frappe

    settings = frappe.get_single("Stock Settings")
    settings.set("auto_create_serial_and_batch_bundle_for_outward", 1)
    settings.set("pick_serial_and_batch_based_on", "Expiry")
    settings.save(ignore_permissions=True)


SSO_PROVIDER_PRESETS = {
    "google": {
        "provider_name": "Google",
        "base_url": "https://accounts.google.com",
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "access_token_url": "https://oauth2.googleapis.com/token",
        "api_endpoint": "https://openidconnect.googleapis.com/v1/userinfo",
        "redirect_url": "/api/method/frappe.integrations.oauth2_logins.login_via_google",
        "auth_url_data": '{"scope": "openid email profile"}',
    },
    "microsoft": {
        "provider_name": "Office 365",
        "base_url": "https://login.microsoftonline.com/common",
        "authorize_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        "access_token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "api_endpoint": "https://graph.microsoft.com/oidc/userinfo",
        "redirect_url": "/api/method/frappe.integrations.oauth2_logins.login_via_office365",
        "auth_url_data": '{"scope": "openid email profile"}',
    },
}


def configure_enterprise_sso(provider: str, client_id: str, client_secret: str) -> dict:
    """Configure Frappe Social Login Key for Google Workspace or Microsoft Entra ID (ROLE-05)."""
    import frappe

    frappe.only_for(["System Manager", "Pharmacy Owner"])
    if not (client_id or "").strip() or not (client_secret or "").strip():
        frappe.throw("Both client_id and client_secret are required.")
    key = provider.strip().lower()
    if key not in SSO_PROVIDER_PRESETS:
        raise ValueError(f"Unsupported SSO provider '{provider}'. Choose 'google' or 'microsoft'.")
    preset = SSO_PROVIDER_PRESETS[key]
    existing = frappe.db.exists("Social Login Key", {"provider_name": preset["provider_name"]})
    if existing:
        doc = frappe.get_doc("Social Login Key", existing)
    else:
        doc = frappe.get_doc({"doctype": "Social Login Key", "social_login_provider": preset["provider_name"]})
    doc.update({**preset, "client_id": client_id.strip(), "client_secret": client_secret.strip(), "enable_social_login": 1})
    doc.save(ignore_permissions=True)
    return {"provider": preset["provider_name"], "name": doc.name, "enabled": True}
