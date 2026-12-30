// Set-up steps of a pharmacy that belong in the back office, not on a till: outside systems, support access, ZATCA, privacy.
(() => {
	const API = "nexus_pharmacy.api.";
	const ask = (title, fields, method, args, done) => {
		const d = new frappe.ui.Dialog({
			title,
			fields,
			primary_action_label: __("Save"),
			primary_action(values) {
				frappe.call({
					method: API + method,
					args: { ...args, ...values },
					freeze: true,
					callback({ message }) {
						d.hide();
						done(message || {});
					},
				});
			},
		});
		d.show();
	};
	// A key is shown this once, so it stays on screen until the person closes it.
	const showOnce = (title, value) =>
		frappe.msgprint({
			title,
			indicator: "orange",
			message: `<p>${__("Copy it now. It isn't shown again.")}</p><pre style="user-select:all">${frappe.utils.escape_html(value)}</pre>`,
		});

	frappe.ui.form.on("Company", {
		refresh(frm) {
			if (frm.is_new()) return;
			const company = frm.doc.name;
			const outside = __("Outside systems");
			frm.add_custom_button(__("New API key"), () => ask(__("New API key"), [
				{ fieldname: "label", label: __("Used for"), fieldtype: "Data", reqd: 1 },
				{ fieldname: "scopes", label: __("May read (items, stock, orders, sales)"), fieldtype: "Data", default: "items,stock", reqd: 1 },
			], "integrations.create_api_key", { company }, (r) => showOnce(__("API key"), r.key)), outside);
			frm.add_custom_button(__("New webhook"), () => ask(__("New webhook"), [
				{ fieldname: "url", label: __("Address (https)"), fieldtype: "Data", reqd: 1 },
				{ fieldname: "events", label: __("Events"), fieldtype: "Data", default: "sale.created,sale.returned,order.updated,purchase.received", reqd: 1 },
			], "integrations.save_webhook", { company }, (r) => showOnce(__("Signing secret"), r.secret)), outside);
			frm.add_custom_button(__("API keys and webhooks"), () => frappe.set_route("List", "Pharmacy API Key", { company }), outside);

			const access = __("Support access");
			frm.add_custom_button(__("Allow a support person in"), () => ask(__("Allow support access"), [
				{ fieldname: "support_user", label: __("Support person"), fieldtype: "Link", options: "User", reqd: 1 },
				{ fieldname: "hours", label: __("Hours (1 to 72)"), fieldtype: "Int", default: 4, reqd: 1 },
				{ fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1 },
			], "integrations.grant_support_access", { company }, (r) => frappe.show_alert({ message: __("Allowed until {0}", [r.expires_at]), indicator: "green" })), access);
			frm.add_custom_button(__("Who was let in"), () => frappe.set_route("List", "Support Access Grant", { company }), access);

			frm.add_custom_button(__("DPIA form"), () => frappe.call({
				method: API + "privacy.build_dpia_template",
				args: { company, country_pack: frm.doc.country_pack },
				callback({ message }) {
					const esc = frappe.utils.escape_html;
					const win = window.open("", "_blank");
					if (!win) return;
					win.document.write(`<meta charset="utf-8"><title>DPIA</title><h1>${esc(message.company)}</h1>` +
						message.sections.map((s) => `<h2>${esc(s.id)}. ${esc(s.title)}</h2><p>${esc(s.prompt)}</p><div contenteditable style="border:1px solid #999;min-height:7em"></div>`).join(""));
					win.document.close();
				},
			}), __("Privacy"));

			if (frm.doc.country_pack === "Saudi Arabia") {
				frm.add_custom_button(__("Connect to ZATCA"), () => ask(__("Connect to ZATCA"), [
					{ fieldname: "otp", label: __("6-digit code from the Fatoora portal"), fieldtype: "Data", reqd: 1 },
				], "integrations.onboard_zatca", { company }, (r) => frappe.msgprint(`${frappe.utils.escape_html(r.status || "")} ${frappe.utils.escape_html(r.reason || "")}`)), __("Saudi Arabia"));
			}
		},
	});
})();
