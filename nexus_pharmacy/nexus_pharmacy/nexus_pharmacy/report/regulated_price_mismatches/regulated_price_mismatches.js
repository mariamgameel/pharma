frappe.query_reports["Regulated Price Mismatches"] = {
	onload(report) {
		report.page.add_inner_button(__("Fix Price for Item..."), () => {
			const d = new frappe.ui.Dialog({
				title: __("Align Shelf Price to Regulated Public Price"),
				fields: [
					{ fieldname: "item_code", label: __("Item"), fieldtype: "Link", options: "Item", reqd: 1 },
					{
						fieldname: "price_list",
						label: __("Price List"),
						fieldtype: "Link",
						options: "Price List",
						default: "Standard Selling",
						reqd: 1,
					},
				],
				primary_action_label: __("Fix Price"),
				primary_action(values) {
					frappe.call({
						method: "nexus_pharmacy.api.catalog.fix_regulated_price_mismatch",
						args: values,
						freeze: true,
						callback({ message }) {
							d.hide();
							report.refresh();
							frappe.show_alert({
								message: __("Updated {0} to {1}", [message.item_code, message.unit_price]),
								indicator: "green",
							});
						},
					});
				},
			});
			d.show();
		});
	},
};
