frappe.pages["reorder-suggestions"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Reorder Suggestions"),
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
	const warehouseField = page.add_field({
		fieldname: "warehouse",
		label: __("Branch Warehouse"),
		fieldtype: "Link",
		options: "Warehouse",
		reqd: 1,
	});
	const supplierField = page.add_field({
		fieldname: "supplier",
		label: __("Supplier"),
		fieldtype: "Link",
		options: "Supplier",
	});

	let currentRows = [];
	const $body = $('<div class="p-4"></div>').appendTo(page.body);

	function render() {
		if (!currentRows.length) {
			$body.html(`<p class="text-muted">${__("Select a warehouse and click Refresh to view reorder suggestions.")}</p>`);
			return;
		}
		const rowsHtml = currentRows
			.map(
				(r, idx) => `
				<tr>
					<td><input type="checkbox" class="np-po-chk" data-idx="${idx}" checked /></td>
					<td><strong>${frappe.utils.escape_html(r.item_code)}</strong><br><small class="text-muted">${frappe.utils.escape_html(r.brand_name_en || "")}</small></td>
					<td class="text-right">${r.current_stock}</td>
					<td class="text-right">${r.pending_po_qty}</td>
					<td class="text-right">${r.min_level}</td>
					<td class="text-right"><input type="number" min="0" step="1" class="form-control input-xs np-po-qty" data-idx="${idx}" value="${r.suggested_qty}" style="width:90px;display:inline-block" /></td>
				</tr>`
			)
			.join("");
		$body.html(`
			<table class="table table-bordered table-sm">
				<thead>
					<tr>
						<th style="width:36px"></th>
						<th>${__("Item")}</th>
						<th class="text-right">${__("Current Stock")}</th>
						<th class="text-right">${__("Pending PO")}</th>
						<th class="text-right">${__("Min Level")}</th>
						<th class="text-right">${__("Order Qty")}</th>
					</tr>
				</thead>
				<tbody>${rowsHtml}</tbody>
			</table>
		`);
	}

	function load() {
		const warehouse = warehouseField.get_value();
		if (!warehouse) {
			frappe.msgprint(__("Select a Branch Warehouse first."));
			return;
		}
		frappe.call({
			method: "nexus_pharmacy.api.transfers.get_suggested_purchase_orders",
			args: { warehouse },
			freeze: true,
			callback({ message }) {
				currentRows = message || [];
				render();
			},
		});
	}

	page.set_secondary_action(__("Refresh"), load);
	page.set_primary_action(__("Create Purchase Order"), () => {
		const company = companyField.get_value();
		const warehouse = warehouseField.get_value();
		const supplier = supplierField.get_value();
		if (!company || !warehouse || !supplier) {
			frappe.msgprint(__("Company, Warehouse, and Supplier are required."));
			return;
		}
		const selected = [];
		$body.find(".np-po-chk:checked").each((_, el) => {
			const idx = Number($(el).data("idx"));
			const qty = Number($body.find(`.np-po-qty[data-idx="${idx}"]`).val() || 0);
			if (qty > 0 && currentRows[idx]) {
				selected.push({ item_code: currentRows[idx].item_code, qty });
			}
		});
		if (!selected.length) {
			frappe.msgprint(__("Select at least one item with quantity > 0."));
			return;
		}
		frappe.call({
			method: "nexus_pharmacy.api.transfers.create_purchase_order_from_suggestions",
			args: { company, warehouse, supplier, items_json: JSON.stringify(selected) },
			freeze: true,
			callback({ message }) {
				if (message && message.purchase_order) {
					frappe.show_alert({ message: __("Created Purchase Order {0}", [message.purchase_order]), indicator: "green" });
					frappe.set_route("Form", "Purchase Order", message.purchase_order);
				}
			},
		});
	});

	render();
};
