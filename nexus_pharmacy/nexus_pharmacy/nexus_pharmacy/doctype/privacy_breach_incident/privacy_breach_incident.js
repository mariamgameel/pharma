frappe.ui.form.on("Privacy Breach Incident", {
	refresh(frm) {
		if (frm.is_new()) return;

		if (frm.doc.deadline_72h && ["Detected", "Investigating"].includes(frm.doc.status)) {
			const msLeft = new Date(frm.doc.deadline_72h).getTime() - Date.now();
			const hrsLeft = Math.max(0, Math.round((msLeft / 3600000) * 10) / 10);
			const color = hrsLeft <= 24 ? "red" : "orange";
			frm.dashboard.set_headline_alert(
				__("72-Hour Regulatory Deadline: {0} ({1}h remaining)", [frm.doc.deadline_72h, hrsLeft]),
				color
			);
		}

		const openDraft = (audience, title) => {
			frappe.call({
				method: "nexus_pharmacy.api.privacy.generate_breach_notification_draft",
				args: {
					incident_name: frm.doc.name,
					audience,
					language: "ar",
				},
				freeze: true,
				callback({ message }) {
					if (!message) return;
					const d = new frappe.ui.Dialog({
						title,
						size: "large",
						fields: [
							{ fieldname: "subject", label: __("Subject"), fieldtype: "Data", default: message.subject, read_only: 1 },
							{ fieldname: "body", label: __("Notification Draft"), fieldtype: "Text", default: message.body },
						],
						primary_action_label: __("Copy Draft"),
						primary_action(vals) {
							navigator.clipboard?.writeText(`${vals.subject}\n\n${vals.body}`);
							frappe.show_alert({ message: __("Draft copied to clipboard."), indicator: "green" });
							d.hide();
						},
					});
					d.show();
				},
			});
		};

		frm.add_custom_button(
			__("Authority Notice (PDPC / SDAIA / GDPR)"),
			() => openDraft("authority", __("Data Protection Authority Breach Notice")),
			__("Notification Templates")
		);
		frm.add_custom_button(
			__("Data Subject Notice"),
			() => openDraft("data_subjects", __("Affected Data Subjects Breach Notice")),
			__("Notification Templates")
		);
	},
});
