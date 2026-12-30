frappe.ui.form.on("Insurance Claim", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status !== "Rejected") return;

		frm.add_custom_button(__("Resubmit Claim"), () => {
			const d = new frappe.ui.Dialog({
				title: __("Resubmit Rejected Claim"),
				fields: [
					{
						fieldname: "correction_note",
						label: __("Correction Note"),
						fieldtype: "Small Text",
						reqd: 1,
					},
					{
						fieldname: "corrected_amount",
						label: __("Corrected Insurer Share (optional)"),
						fieldtype: "Currency",
						default: frm.doc.insurer_share,
					},
				],
				primary_action_label: __("Resubmit"),
				primary_action(values) {
					frappe.call({
						method: "nexus_pharmacy.api.insurance.resubmit_claim",
						args: {
							claim_name: frm.doc.name,
							correction_note: values.correction_note,
							corrected_amount: values.corrected_amount,
						},
						freeze: true,
						callback() {
							d.hide();
							frm.reload_doc();
							frappe.show_alert({ message: __("Claim resubmitted."), indicator: "green" });
						},
					});
				},
			});
			d.show();
		});
	},
});
