// Who may do what (ROLE-01, ROLE-05, NFR-08): branch limits on a user, copies of a role, single sign-on, two-step sign-in.
(() => {
	const call = (method, args, then) => frappe.call({ method: "nexus_pharmacy.api." + method, args, freeze: true, callback: ({ message }) => then(message || {}) });
	const done = (text) => frappe.show_alert({ message: text, indicator: "green" });

	frappe.ui.form.on("User", {
		refresh(frm) {
			if (frm.is_new()) return;
			frm.add_custom_button(__("Limit to branches"), () => {
				frappe.prompt(
					[{ fieldname: "warehouses", label: __("Branches"), fieldtype: "MultiSelectList", reqd: 1, get_data: (txt) => frappe.db.get_link_options("Warehouse", txt, { is_group: 0 }) }],
					(v) => call("security.assign_user_branch_scope", { user: frm.doc.name, warehouses: v.warehouses }, () => done(__("Saved"))),
					__("Limit to branches")
				);
			}, __("Pharmacy"));
			frm.add_custom_button(__("Single sign-on"), () => {
				frappe.prompt(
					[
						{ fieldname: "provider", label: __("Provider"), fieldtype: "Select", options: "google\nmicrosoft", reqd: 1 },
						{ fieldname: "client_id", label: __("Client ID"), fieldtype: "Data", reqd: 1 },
						{ fieldname: "client_secret", label: __("Client secret"), fieldtype: "Password", reqd: 1 },
					],
					(v) => call("security.configure_sso_provider", v, () => done(__("Staff can now sign in with this provider"))),
					__("Single sign-on")
				);
			}, __("Pharmacy"));
			frm.add_custom_button(__("Two-step sign-in"), () => {
				frappe.confirm(
					__("Owners and managers will need an authenticator app at their next sign-in. Emails must work first, because the QR code is sent by email. Switch it on?"),
					() => call("security.require_two_factor", {}, (r) => done(__("Two-step sign-in is on for: {0}", [r.roles.join(", ")])))
				);
			}, __("Pharmacy"));
		},
	});

	frappe.ui.form.on("Role", {
		refresh(frm) {
			if (frm.is_new()) return;
			frm.add_custom_button(__("Copy with other permissions"), () => {
				frappe.prompt(
					[
						{ fieldname: "new_role_name", label: __("New role"), fieldtype: "Data", reqd: 1 },
						{ fieldname: "permission_flags", label: __("Permissions, separated by commas"), fieldtype: "Small Text", default: frm.doc.pharmacy_permission_flags || "", reqd: 1 },
					],
					(v) => call("security.clone_pharmacy_role", { source_role: frm.doc.name, ...v }, (r) => frappe.set_route("Form", "Role", r.role)),
					__("Copy role")
				);
			}, __("Pharmacy"));
		},
	});
})();
