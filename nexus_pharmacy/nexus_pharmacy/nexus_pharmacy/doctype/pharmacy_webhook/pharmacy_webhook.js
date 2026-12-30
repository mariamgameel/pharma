frappe.ui.form.on("Pharmacy Webhook", {
	refresh(frm) {
		if (frm.doc.active) {
			frm.add_custom_button(__("Stop this webhook"), () =>
				frappe.call({ method: "nexus_pharmacy.api.integrations.stop_webhook", args: { name: frm.doc.name }, freeze: true, callback: () => frm.reload_doc() })
			);
		}
	},
});
