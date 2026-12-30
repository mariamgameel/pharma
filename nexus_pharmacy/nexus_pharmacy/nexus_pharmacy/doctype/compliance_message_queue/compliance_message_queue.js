frappe.ui.form.on("Compliance Message Queue", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status === "Accepted") return;
		frm.add_custom_button(__("Send Again"), () =>
			frappe.call({
				method: "nexus_pharmacy.api.eta.send_again",
				args: { name: frm.doc.name },
				freeze: true,
				callback: ({ message }) => {
					frm.reload_doc();
					const ok = message.status === "Accepted";
					frappe.show_alert({ message: ok ? __("Accepted") : message.error_message, indicator: ok ? "green" : "red" }, 10);
				},
			})
		);
	},
});
