frappe.ui.form.on("Item", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(
			__("Compare Supplier Prices"),
			() => {
				frappe.call({
					method: "nexus_pharmacy.api.catalog.compare_supplier_prices",
					args: { item_code: frm.doc.name },
					freeze: true,
					callback({ message }) {
						const rows = message || [];
						const html = rows.length
							? `<table class="table table-bordered table-sm">
								<thead>
									<tr>
										<th>${__("Supplier")}</th>
										<th>${__("Price List")}</th>
										<th class="text-right">${__("Buying Rate")}</th>
										<th>${__("Valid From")}</th>
										<th>${__("Valid Upto")}</th>
									</tr>
								</thead>
								<tbody>
									${rows
										.map(
											(r) => `<tr>
												<td>${frappe.utils.escape_html(r.supplier || "-")}</td>
												<td>${frappe.utils.escape_html(r.price_list || "")}</td>
												<td class="text-right"><strong>${format_currency(r.price_list_rate, r.currency)}</strong></td>
												<td>${frappe.utils.escape_html(r.valid_from || "")}</td>
												<td>${frappe.utils.escape_html(r.valid_upto || "")}</td>
											</tr>`
										)
										.join("")}
								</tbody>
							</table>`
							: `<p class="text-muted">${__("No buying Item Prices found for this item.")}</p>`;

						const d = new frappe.ui.Dialog({
							title: __("Supplier Price Comparison — {0}", [frm.doc.item_name || frm.doc.name]),
							fields: [{ fieldtype: "HTML", options: html }],
						});
						d.show();
					},
				});
			},
			__("Pharmacy")
		);
	},
});
