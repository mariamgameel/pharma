from __future__ import annotations

import frappe
from frappe.model.document import Document


class DataRetentionPolicy(Document):
    def validate(self):
        if int(self.get("retention_years") or 0) < 1:
            frappe.throw("Retention Period (Years) must be at least 1 year.")
