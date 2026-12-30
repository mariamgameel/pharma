frappe.listview_settings["Insurance Claim"] = {
	onload(listview) {
		listview.page.add_action_item(__("Export TPA Batch (CSV)"), () => {
			const names = listview.get_checked_items(true);
			if (!names.length) {
				frappe.msgprint(__("Please select at least one Insurance Claim."));
				return;
			}
			frappe.call({
				method: "nexus_pharmacy.api.insurance.export_tpa_batch",
				args: { claim_names: JSON.stringify(names) },
				freeze: true,
				callback({ message }) {
					if (!message || !message.csv) return;
					const blob = new Blob([message.csv], { type: "text/csv;charset=utf-8;" });
					const url = URL.createObjectURL(blob);
					const a = document.createElement("a");
					a.href = url;
					a.download = message.filename || "egypt-tpa-batch.csv";
					a.click();
					URL.revokeObjectURL(url);
					frappe.show_alert({
						message: __("Exported {0} claims to CSV.", [message.count]),
						indicator: "green",
					});
				},
			});
		});
	},
};
