from datetime import timedelta
from frappe.model.document import Document
from frappe.utils import get_datetime


class PrivacyBreachIncident(Document):
	def validate(self):
		if self.detected_at and not self.deadline_72h:
			self.deadline_72h = get_datetime(self.detected_at) + timedelta(hours=72)
