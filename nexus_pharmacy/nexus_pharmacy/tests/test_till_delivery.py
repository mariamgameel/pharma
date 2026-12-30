import unittest

from nexus_pharmacy.api.delivery import edit_outcome


class TestTillDelivery(unittest.TestCase):
    def server(self, status, version="v2"):
        return {"status": status, "version": version}

    def test_new_and_up_to_date_changes_are_applied(self):
        self.assertEqual(edit_outcome(None, {"status": "Confirmed"}), "apply")
        self.assertEqual(edit_outcome(self.server("Confirmed"), {"status": "Out for Delivery", "version": "v2"}), "apply")

    def test_a_change_made_on_an_old_copy_does_not_overwrite(self):
        self.assertEqual(edit_outcome(self.server("Cancelled"), {"status": "Out for Delivery", "version": "v1"}), "keep")

    def test_delivery_is_final(self):
        self.assertEqual(edit_outcome(self.server("Cancelled"), {"status": "Delivered", "version": "v1"}), "apply")
        self.assertEqual(edit_outcome(self.server("Delivered"), {"status": "Cancelled", "version": "v2"}), "keep")

    def test_sending_a_closed_order_again_changes_nothing(self):
        self.assertEqual(edit_outcome(self.server("Delivered"), {"status": "Delivered", "version": "v1"}), "same")
