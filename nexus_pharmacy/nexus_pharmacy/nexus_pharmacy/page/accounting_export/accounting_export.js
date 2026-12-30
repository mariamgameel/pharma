frappe.pages["accounting-export"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("External Accounting Export"),
		single_column: true,
	});

	const companyField = page.add_field({
		fieldname: "company",
		label: __("Company"),
		fieldtype: "Link",
		options: "Company",
		default: frappe.defaults.get_user_default("Company"),
		reqd: 1,
	});
	const fromField = page.add_field({
		fieldname: "from_date",
		label: __("From Date"),
		fieldtype: "Date",
		default: frappe.datetime.month_start(),
		reqd: 1,
	});
	const toField = page.add_field({
		fieldname: "to_date",
		label: __("To Date"),
		fieldtype: "Date",
		default: frappe.datetime.get_today(),
		reqd: 1,
	});
	const targetField = page.add_field({
		fieldname: "target_system",
		label: __("Target System"),
		fieldtype: "Select",
		options: "daftra\nqoyod\nodoo",
		default: "daftra",
		reqd: 1,
	});

	const $status = $(`<div class="p-4 text-muted">${__("Choose a date range and target accounting format, then click Download CSV.")}</div>`).appendTo(page.body);

	page.set_primary_action(__("Download CSV"), () => {
		const company = companyField.get_value();
		const from_date = fromField.get_value();
		const to_date = toField.get_value();
		const target_system = targetField.get_value();
		if (!company || !from_date || !to_date) {
			frappe.msgprint(__("Company, From Date, and To Date are required."));
			return;
		}
		frappe.call({
			method: "nexus_pharmacy.api.accounting_export.export_gl_journals",
			args: { company, from_date, to_date, target_system },
			freeze: true,
			callback({ message }) {
				if (!message || !message.csv) return;
				const blob = new Blob([message.csv], { type: "text/csv;charset=utf-8;" });
				const url = URL.createObjectURL(blob);
				const a = document.createElement("a");
				a.href = url;
				a.download = message.filename || "journals.csv";
				a.click();
				URL.revokeObjectURL(url);
				$status.html(`<div class="alert alert-success">${__("Exported {0} GL rows to {1}.", [message.count, frappe.utils.escape_html(message.filename)])}</div>`);
			},
		});
	});
};
