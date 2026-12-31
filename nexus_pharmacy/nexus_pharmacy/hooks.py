app_name = "nexus_pharmacy"
app_title = "Nexus Pharmacy"
app_publisher = "Nexus PharmaOS Team"
app_description = "Pharmacy management system extension for ERPNext v15 (Phases 1-3)"
app_email = "dev@nexuspharmaos.local"
app_license = "MIT"

required_apps = ["frappe", "erpnext"]

after_install = "nexus_pharmacy.setup.install.after_install"
setup_wizard_complete = "nexus_pharmacy.setup.install.seed_default_master_records"
after_migrate = ["nexus_pharmacy.setup.install.create_default_roles", "nexus_pharmacy.setup.install.sync_custom_fields", "nexus_pharmacy.setup.install.ensure_delivery_fee_item"]

doctype_js = {
    "Customer": "public/js/customer_privacy.js",
    "Item": "public/js/item_pharmacy.js",
    "Company": "public/js/company_pharmacy.js",
    "User": "public/js/access_pharmacy.js",
    "Role": "public/js/access_pharmacy.js",
}

_stock = "nexus_pharmacy.doc_events.stock_entry"
_plan = "nexus_pharmacy.doc_events.plan"
_audit = "nexus_pharmacy.doc_events.audit"
_api = "nexus_pharmacy.api"
_logged = {"on_update": f"{_audit}.log_master_change", "on_trash": f"{_audit}.log_master_delete"}

# A support person gets in only while an owner's consent counts.
# The tills' shared account works only with the key of a connected till.
auth_hooks = ["nexus_pharmacy.api.integrations.check_support_access", "nexus_pharmacy.api.devices.check_till_device"]

doc_events = {
    "User": {
        "before_save": "nexus_pharmacy.api.security.hash_user_pin_before_save",
        **_logged,
    },
    # Every change to what the pharmacy runs on is kept in the audit log.
    **{
        doctype: _logged
        for doctype in (
            "Item", "Item Price", "Role", "Company", "Supplier", "Customer", "Warehouse", "Insurance Contract",
            "Delivery Zone", "POS Device Registry", "Report Schedule", "Data Retention Policy", "SMS Settings",
        )
    },
    # What the plan includes
    "POS Profile": {**_logged, "validate": f"{_plan}.check_till"},
    "User Permission": {**_logged, "before_insert": f"{_plan}.check_person"},
    "POS Invoice": {
        "validate": "nexus_pharmacy.doc_events.pos_invoice.validate_pos_invoice",
        "on_submit": [
            "nexus_pharmacy.doc_events.pos_invoice.on_submit_pos_invoice",
            f"{_api}.alerts.on_sale",
            f"{_api}.integrations.on_sale",
        ],
        "on_cancel": "nexus_pharmacy.doc_events.pos_invoice.validate_pos_invoice_cancel",
        "on_trash": f"{_audit}.prevent_posted_tax_doc_delete",
    },
    "POS Closing Entry": {
        "on_submit": f"{_api}.alerts.on_shift_close",
    },
    "Sales Invoice": {
        "validate": f"{_stock}.block_controlled_outside_pos",
        "on_submit": "nexus_pharmacy.doc_events.sales_invoice.on_submit_sales_invoice",
        "on_trash": f"{_audit}.prevent_posted_tax_doc_delete",
    },
    "Delivery Note": {
        "validate": f"{_stock}.block_controlled_outside_pos",
    },
    "Purchase Receipt": {
        "validate": f"{_stock}.validate_purchase_receipt",
        "on_submit": [f"{_stock}.on_submit_purchase_receipt", f"{_api}.integrations.on_purchase"],
        "on_cancel": f"{_stock}.on_cancel_purchase_receipt",
    },
    "Purchase Invoice": {
        "on_submit": f"{_stock}.on_submit_purchase_invoice",
        "on_cancel": f"{_stock}.on_cancel_purchase_invoice",
    },
    "Stock Entry": {
        "validate": f"{_stock}.validate_stock_entry",
        "on_submit": f"{_stock}.on_submit_stock_entry",
        "on_cancel": f"{_stock}.on_cancel_stock_entry",
    },
    "Stock Reconciliation": {
        "validate": f"{_stock}.validate_stock_reconciliation",
        "on_submit": f"{_stock}.on_submit_stock_reconciliation",
        "on_cancel": f"{_stock}.on_cancel_stock_reconciliation",
    },
    "Delivery Order": {
        "validate": f"{_stock}.validate_delivery_order",
        "on_update": [f"{_api}.alerts.on_delivery_order", f"{_api}.integrations.on_order"],
    },
    "Pharmacy Audit Log": {
        "on_trash": f"{_audit}.prevent_audit_log_delete",
        "before_save": f"{_audit}.prevent_audit_log_modify",
    },
    "Controlled Drug Register Entry": {
        "before_insert": f"{_audit}.protect_register_origin",
        "before_save": f"{_audit}.prevent_register_modify",
        "on_trash": f"{_audit}.prevent_legal_record_delete",
    },
    "Prescription": {
        "on_trash": f"{_audit}.prevent_legal_record_delete",
    },
}

scheduler_events = {
    "cron": {
        "*/5 * * * *": [
            "nexus_pharmacy.api.pos.dispatch_pending_compliance_messages",
            "nexus_pharmacy.api.eta.check_submitted_receipts",
        ],
        "0 22 * * *": ["nexus_pharmacy.api.alerts.send_daily_owner_summaries"],
        "30 2 * * *": ["nexus_pharmacy.setup.backup.nightly"],
    },
    "hourly": [
        "nexus_pharmacy.api.privacy.check_breach_deadlines",
        "nexus_pharmacy.api.integrations.close_expired_support_access",
    ],
    "daily": [
        "nexus_pharmacy.api.transfers.check_low_stock_alerts",
        "nexus_pharmacy.api.privacy.enforce_data_retention",
        "nexus_pharmacy.api.messaging.send_due_refill_reminders",
        "nexus_pharmacy.api.reports.send_scheduled_reports",
        "nexus_pharmacy.api.integrations.scheduled_reconciliation",
    ],
}
