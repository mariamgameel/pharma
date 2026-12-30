frappe.ui.form.on("Support Access Grant", {
	refresh(frm) {
		if (!frm.doc.revoked && !frm.is_new()) {
			frm.add_custom_button(__("Stop access now"), () =>
				frappe.call({ method: "nexus_pharmacy.api.integrations.revoke_support_access", args: { name: frm.doc.name }, freeze: true, callback: () => frm.reload_doc() })
			);
		}
	},
});
