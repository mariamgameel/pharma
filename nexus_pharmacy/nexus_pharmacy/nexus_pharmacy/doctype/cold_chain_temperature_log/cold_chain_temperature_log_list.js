frappe.listview_settings["Cold Chain Temperature Log"] = {
	add_fields: ["temperature_c", "out_of_range", "severity"],
	get_indicator(doc) {
		if (doc.out_of_range) {
			return [__("{0}°C — {1}", [doc.temperature_c, doc.severity || "Excursion"]), "red", "out_of_range,=,1"];
		}
		return [__("{0}°C — Normal", [doc.temperature_c]), "green", "out_of_range,=,0"];
	},
	onload(listview) {
		listview.page.add_inner_button(__("Log Fridge Reading"), () => {
			const d = new frappe.ui.Dialog({
				title: __("Log Cold-Chain Temperature (2–8°C)"),
				fields: [
					{
						fieldname: "company",
						label: __("Company"),
						fieldtype: "Link",
						options: "Company",
						default: frappe.defaults.get_user_default("Company"),
						reqd: 1,
					},
					{
						fieldname: "fridge_warehouse",
						label: __("Fridge Warehouse"),
						fieldtype: "Link",
						options: "Warehouse",
						reqd: 1,
					},
					{
						fieldname: "temperature_c",
						label: __("Temperature (°C)"),
						fieldtype: "Float",
						reqd: 1,
					},
					{
						fieldname: "source",
						label: __("Source"),
						fieldtype: "Select",
						options: "Manual\nIoT Sensor",
						default: "Manual",
					},
				],
				primary_action_label: __("Save Reading"),
				primary_action(values) {
					frappe.call({
						method: "nexus_pharmacy.api.cold_chain.log_fridge_reading",
						args: values,
						freeze: true,
						callback({ message }) {
							d.hide();
							listview.refresh();
							frappe.show_alert({
								message: message.out_of_range
									? __("EXCURSION ALERT: {0}°C ({1})", [message.temperature_c, message.severity])
									: __("Logged {0}°C (Normal)", [message.temperature_c]),
								indicator: message.out_of_range ? "red" : "green",
							});
						},
					});
				},
			});
			d.show();
		});
	},
};
