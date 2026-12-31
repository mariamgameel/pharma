frappe.ui.form.on("POS Device Registry", {
	refresh(frm) {
		if (frm.is_new()) return;
		const call = (method, callback) =>
			frappe.call({ method: `nexus_pharmacy.api.devices.${method}`, args: { device: frm.doc.name }, freeze: true, callback });
		if (frm.doc.active) {
			const connect = () =>
				call("create_pairing_code", ({ message }) => {
					if (!message) return;
					frappe.msgprint({
						title: __("Connect this till"),
						indicator: "green",
						message: `<p>${__("Open the till on its computer and type this code within {0} minutes. It works once.", [message.minutes])}</p>
							<pre style="user-select:all;font-size:24px;text-align:center">${frappe.utils.escape_html(message.code)}</pre>`,
					});
				});
			frm.add_custom_button(__("Connect a computer"), () =>
				frm.doc.paired_at
					? frappe.confirm(__("A computer is already connected as this till. It stops working when the new one connects. Go on?"), connect)
					: connect()
			);
		}
		if (frm.doc.paired_at) {
			frm.add_custom_button(__("Disconnect"), () =>
				frappe.confirm(__("The computer can still sell offline, but can't send sales until it is connected again. Disconnect it?"), () =>
					call("disconnect_till", () => frm.reload_doc())
				)
			);
		}
	},
});
