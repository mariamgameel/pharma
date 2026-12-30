frappe.listview_settings["Privacy Breach Incident"] = {
	add_fields: ["status", "deadline_72h"],
	get_indicator(doc) {
		if (doc.status === "Closed" || doc.status === "Authority Notified" || doc.status === "Subjects Notified") {
			return [__(doc.status), "green", `status,=,${doc.status}`];
		}
		if (doc.deadline_72h) {
			const hoursLeft = (frappe.datetime.str_to_obj(doc.deadline_72h) - new Date()) / 3600000;
			if (hoursLeft <= 0) {
				return [__("OVERDUE (72h)"), "red", `status,=,${doc.status}`];
			}
			if (hoursLeft <= 24) {
				return [__("{0}h left", [hoursLeft.toFixed(1)]), "red", `status,=,${doc.status}`];
			}
			if (hoursLeft <= 48) {
				return [__("{0}h left", [hoursLeft.toFixed(1)]), "orange", `status,=,${doc.status}`];
			}
			return [__("{0}h left", [hoursLeft.toFixed(0)]), "blue", `status,=,${doc.status}`];
		}
		return [__(doc.status || "Detected"), "orange", `status,=,${doc.status || "Detected"}`];
	},
};
