frappe.ui.form.on("Pharmacy API Key", {
	refresh(frm) {
		if (frm.doc.active) {
			frm.add_custom_button(__("Stop this key"), () =>
				frappe.call({ method: "nexus_pharmacy.api.integrations.revoke_api_key", args: { name: frm.doc.name }, freeze: true, callback: () => frm.reload_doc() })
			);
		}
	},
});
