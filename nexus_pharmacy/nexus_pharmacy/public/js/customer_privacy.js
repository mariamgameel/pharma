frappe.ui.form.on("Customer", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(
			__("Record Consent"),
			() => {
				const d = new frappe.ui.Dialog({
					title: __("Record Customer Consent (PDPL)"),
					fields: [
						{
							fieldname: "purpose",
							label: __("Purpose"),
							fieldtype: "Select",
							options: "transactional\nrefill_reminders\nmarketing\nai_health_segments",
							reqd: 1,
						},
						{
							fieldname: "granted",
							label: __("Granted"),
							fieldtype: "Check",
							default: 1,
						},
						{
							fieldname: "channel",
							label: __("Channel"),
							fieldtype: "Select",
							options: "POS\nDesk\nPaper\nWeb\nApp\nWhatsApp",
							default: "Desk",
							reqd: 1,
						},
						{
							fieldname: "wording_version",
							label: __("Wording Version"),
							fieldtype: "Data",
							default: "v1.0",
							reqd: 1,
						},
						{
							fieldname: "language",
							label: __("Language"),
							fieldtype: "Select",
							options: "ar\nen\nde",
							default: "ar",
						},
					],
					primary_action_label: __("Save Consent"),
					primary_action(values) {
						frappe.call({
							method: "nexus_pharmacy.api.privacy.record_customer_consent",
							args: {
								customer: frm.doc.name,
								purpose: values.purpose,
								granted: Boolean(values.granted),
								channel: values.channel,
								wording_version: values.wording_version,
								language: values.language,
							},
							freeze: true,
							callback() {
								d.hide();
								frm.reload_doc();
								frappe.show_alert({ message: __("Consent recorded."), indicator: "green" });
							},
						});
					},
				});
				d.show();
			},
			__("Privacy")
		);

		frm.add_custom_button(
			__("Export Personal Data (JSON)"),
			() => {
				frappe.call({
					method: "nexus_pharmacy.api.privacy.export_customer_data",
					args: { customer: frm.doc.name, include_unmasked: false },
					freeze: true,
					callback({ message }) {
						const blob = new Blob([JSON.stringify(message, null, 2)], { type: "application/json" });
						const url = URL.createObjectURL(blob);
						const a = document.createElement("a");
						a.href = url;
						a.download = `${frm.doc.name}-personal-data.json`;
						a.click();
						URL.revokeObjectURL(url);
						frappe.show_alert({ message: __("Personal data exported (JSON)."), indicator: "green" });
					},
				});
			},
			__("Privacy")
		);

		frm.add_custom_button(
			__("Export Personal Data (PDF)"),
			() => {
				frappe.call({
					method: "nexus_pharmacy.api.privacy.export_customer_data_pdf",
					args: { customer: frm.doc.name, include_unmasked: false },
					freeze: true,
					callback({ message }) {
						if (!message) return;
						if (message.pdf_base64) {
							const bytes = Uint8Array.from(atob(message.pdf_base64), (c) => c.charCodeAt(0));
							const blob = new Blob([bytes], { type: "application/pdf" });
							const url = URL.createObjectURL(blob);
							const a = document.createElement("a");
							a.href = url;
							a.download = message.filename || `${frm.doc.name}-personal-data.pdf`;
							a.click();
							URL.revokeObjectURL(url);
						} else if (message.html) {
							const win = window.open("", "_blank");
							if (win) {
								win.document.write(message.html);
								win.document.close();
								win.print();
							}
						}
						frappe.show_alert({ message: __("Personal data PDF generated."), indicator: "green" });
					},
				});
			},
			__("Privacy")
		);

		if (!frm.doc.is_anonymized) {
			frm.add_custom_button(
				__("Anonymize Customer"),
				() => {
					const d = new frappe.ui.Dialog({
						title: __("Anonymize Customer PII"),
						fields: [
							{
								fieldtype: "HTML",
								options: `<p class="text-danger">${__(
									"This scrubs personal contact & address details while retaining legal tax and prescription records. This cannot be undone."
								)}</p>`,
							},
							{
								fieldname: "reason",
								label: __("Reason"),
								fieldtype: "Data",
								default: "Data Subject Request",
								reqd: 1,
							},
							{
								fieldname: "confirm_text",
								label: __('Type "ANONYMIZE" to confirm'),
								fieldtype: "Data",
								reqd: 1,
							},
						],
						primary_action_label: __("Anonymize"),
						primary_action(values) {
							if ((values.confirm_text || "").trim() !== "ANONYMIZE") {
								frappe.msgprint(__('Please type "ANONYMIZE" exactly to confirm.'));
								return;
							}
							frappe.call({
								method: "nexus_pharmacy.api.privacy.anonymize_customer",
								args: { customer: frm.doc.name, reason: values.reason },
								freeze: true,
								callback({ message }) {
									d.hide();
									frm.reload_doc();
									frappe.show_alert({
										message: __("Customer anonymized as {0}.", [message.anonymized_label]),
										indicator: "orange",
									});
								},
							});
						},
					});
					d.show();
				},
				__("Privacy")
			);
		}
	},
});
