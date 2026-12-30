frappe.listview_settings["Compliance Message Queue"] = {
	onload(listview) {
		listview.page.add_inner_button(__("Retry All Failed"), () => {
			const company = frappe.defaults.get_user_default("Company");
			if (!company) {
				frappe.msgprint(__("Set a default Company to retry failed compliance messages."));
				return;
			}
			frappe.call({
				method: "nexus_pharmacy.api.dashboard.retry_failed_compliance_messages",
				args: { company },
				freeze: true,
				callback({ message }) {
					listview.refresh();
					frappe.show_alert({
						message: __("Queued {0} failed message(s) for retry.", [(message && message.retried) || 0]),
						indicator: "green",
					});
				},
			});
		});
	},
};
