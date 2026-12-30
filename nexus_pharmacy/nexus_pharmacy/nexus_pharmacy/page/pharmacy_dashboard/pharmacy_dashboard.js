frappe.pages["pharmacy-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Pharmacy Dashboard (All Branches)"),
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
	const branchField = page.add_field({
		fieldname: "branch_warehouse",
		label: __("Branch Warehouse (optional)"),
		fieldtype: "Link",
		options: "Warehouse",
	});
	const dateField = page.add_field({
		fieldname: "as_of_date",
		label: __("As of Date"),
		fieldtype: "Date",
		default: frappe.datetime.get_today(),
	});

	const $body = $('<div class="p-4"></div>').appendTo(page.body);

	function render(data) {
		const k = data.sales || data.sales_kpis || {};
		const exp = data.expiry_risk_at_cost || data.expiry_risk || {};
		const cmp = data.compliance_health || {};
		const appr = data.pending_approvals || {};
		const exp30 = exp.days_30 ?? exp.expiring_30d ?? 0;
		const exp60 = exp.days_60 ?? exp.expiring_60d ?? 0;
		const exp90 = exp.days_90 ?? exp.expiring_90d ?? 0;
		const cashRows = (data.cash_position || [])
			.map((r) => `<tr><td>${frappe.utils.escape_html(r.mode_of_payment || "")}</td><td class="text-right">${format_currency(r.total || 0)}</td></tr>`)
			.join("");
		const segRows = (data.rx_otc_split || [])
			.map((r) => `<tr><td>${frappe.utils.escape_html(r.segment || "")}</td><td class="text-right">${format_currency(r.revenue || 0)}</td></tr>`)
			.join("");

		$body.html(`
			<div class="row mb-4">
				<div class="col-md-3"><div class="card p-3"><div class="text-muted small">${__("Revenue Today")}</div><h3>${format_currency(k.revenue_today || 0)}</h3><small>${__("vs last week")}: ${k.vs_last_week_pct || 0}% (${k.invoice_count || 0} inv)</small></div></div>
				<div class="col-md-3"><div class="card p-3"><div class="text-muted small">${__("Gross Profit")}</div><h3>${format_currency(k.gross_profit_today || 0)}</h3><small>${__("Margin")}: ${k.gross_margin_pct || 0}%</small></div></div>
				<div class="col-md-3"><div class="card p-3"><div class="text-muted small">${__("Compliance Health")}</div><h3>${cmp.eta_failed ?? cmp.failed ?? 0} ${__("Failed")}</h3><small>${__("Queued")}: ${cmp.eta_queued ?? cmp.pending ?? 0} · ${__("Sync Conflicts")}: ${cmp.sync_conflicts || 0}</small></div></div>
				<div class="col-md-3"><div class="card p-3"><div class="text-muted small">${__("Expiry Risk (30d / 60d / 90d)")}</div><div>30d: <strong>${format_currency(exp30)}</strong></div><div>60d: ${format_currency(exp60)} · 90d: ${format_currency(exp90)}</div></div></div>
			</div>
			<div class="row mb-4">
				<div class="col-md-6"><div class="card p-3"><div class="text-muted small">${__("Pending Approvals")}</div><div>${__("Quarantine Returns")}: <strong>${appr.quarantine_returns || 0}</strong> · ${__("Sync Conflicts")}: <strong>${appr.sync_conflicts || 0}</strong></div></div></div>
				<div class="col-md-6"><div class="card p-3"><div class="text-muted small">${__("Supplier Dues (Next 7 Days)")}</div><h4>${format_currency(data.supplier_dues_this_week || 0)}</h4></div></div>
			</div>
			<div class="row">
				<div class="col-md-6">
					<h5>${__("Cash Position by Payment Mode")}</h5>
					<table class="table table-bordered table-sm"><tbody>${cashRows || `<tr><td class="text-muted">${__("No sales")}</td></tr>`}</tbody></table>
				</div>
				<div class="col-md-6">
					<h5>${__("Rx vs OTC Split")}</h5>
					<table class="table table-bordered table-sm"><tbody>${segRows || `<tr><td class="text-muted">${__("No sales")}</td></tr>`}</tbody></table>
				</div>
			</div>
		`);
	}

	function load() {
		const company = companyField.get_value();
		if (!company) return;
		frappe.call({
			method: "nexus_pharmacy.api.dashboard.get_home_dashboard",
			args: {
				company,
				branch_warehouse: branchField.get_value() || null,
				as_of_date: dateField.get_value() || null,
			},
			freeze: true,
			callback({ message }) {
				if (message) render(message);
			},
		});
	}

	page.set_primary_action(__("Refresh"), load);
	page.set_secondary_action(__("Retry Failed ETA"), () => {
		const company = companyField.get_value();
		if (!company) return;
		frappe.call({
			method: "nexus_pharmacy.api.dashboard.retry_failed_compliance_messages",
			args: { company },
			freeze: true,
			callback({ message }) {
				const count = (message && (message.requeued ?? message.retried)) || 0;
				frappe.show_alert({ message: __("Retried {0} message(s).", [count]), indicator: "green" });
				load();
			},
		});
	});

	load();
};
