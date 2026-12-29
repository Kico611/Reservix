import unittest
from datetime import date
from services.postgres.booking.publication_policy import allows_day,week_start

class TestSchedulePublication(unittest.TestCase):
    def test_monday_across_year(self):
        self.assertEqual(week_start(date(2027,1,3)),date(2026,12,28))
    def test_auto_allows(self):
        self.assertTrue(allows_day(None,date(2027,1,4)))
    def test_manual_only_published_week(self):
        self.assertFalse(allows_day(set(),date(2027,1,4)))
        self.assertTrue(allows_day({date(2027,1,4)},date(2027,1,10)))
        self.assertFalse(allows_day({date(2027,1,4)},date(2027,1,11)))
