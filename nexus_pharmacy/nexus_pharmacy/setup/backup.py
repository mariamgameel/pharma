"""A full copy of the database and the uploaded files every night (NFR-10)."""


def nightly() -> None:
    import frappe

    # Large pharmacies need longer than an ordinary job may take.
    frappe.enqueue("nexus_pharmacy.setup.backup.run", queue="long", timeout=4 * 3600, job_id="nexus-nightly-backup", deduplicate=True)


def run() -> str:
    """Older copies go after `keep_backups_for_hours` in the site's settings (35 days)."""
    import frappe
    from frappe.utils.backups import new_backup

    try:
        return str(new_backup(ignore_files=False, compress=True, force=True).backup_path_db)
    except Exception:
        frappe.log_error(title="Nightly backup failed")
        for person in frappe.get_all("Has Role", filters={"role": "Pharmacy Owner", "parenttype": "User"}, pluck="parent"):
            frappe.get_doc({
                "doctype": "Notification Log", "for_user": person, "type": "Alert", "subject": "Last night's backup failed. Tell whoever looks after the server.",
            }).insert(ignore_permissions=True)
        raise
