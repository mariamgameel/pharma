frappe.ui.form.on("Prescription", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(
			__("Print Rx Labels (50×30mm)"),
			() => {
				frappe.call({
					method: "nexus_pharmacy.api.labels.get_prescription_labels",
					args: { prescription_name: frm.doc.name },
					freeze: true,
					callback({ message }) {
						const labels = message || [];
						if (!labels.length) {
							frappe.msgprint(__("No items on this prescription."));
							return;
						}
						const w = window.open("", "_blank", "width=420,height=600");
						if (!w) return;
						const body = labels.map((l) => `<div style="page-break-after:always">${l.html}</div>`).join("");
						w.document.write(body);
						w.document.close();
						w.focus();
						w.print();
					},
				});
			},
			__("Labels")
		);

		frm.add_custom_button(
			__("Download ZPL (Thermal)"),
			() => {
				frappe.call({
					method: "nexus_pharmacy.api.labels.get_prescription_labels",
					args: { prescription_name: frm.doc.name },
					freeze: true,
					callback({ message }) {
						const zpl = (message || []).map((l) => l.zpl).join("\n\n");
						if (!zpl) return;
						const blob = new Blob([zpl], { type: "text/plain;charset=utf-8" });
						const url = URL.createObjectURL(blob);
						const a = document.createElement("a");
						a.href = url;
						a.download = `${frm.doc.name}-labels.zpl`;
						a.click();
						URL.revokeObjectURL(url);
					},
				});
			},
			__("Labels")
		);
	},
});
