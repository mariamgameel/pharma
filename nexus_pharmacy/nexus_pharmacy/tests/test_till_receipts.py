import unittest

from nexus_pharmacy.api.pos import should_give_up


class TestTaxRetries(unittest.TestCase):
    def test_an_outage_is_waited_out_for_a_day(self):
        self.assertFalse(should_give_up(attempts=200, age_hours=23, unreachable=True))
        self.assertTrue(should_give_up(attempts=1, age_hours=24, unreachable=True))

    def test_a_refusal_is_not_repeated_forever(self):
        self.assertFalse(should_give_up(attempts=9, age_hours=1, unreachable=False))
        self.assertTrue(should_give_up(attempts=10, age_hours=1, unreachable=False))
