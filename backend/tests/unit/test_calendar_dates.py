import unittest
from datetime import date, datetime, timezone
from services.postgres.admin.calendar_service import calendar_dates, aware_time

class TestCalendarDates(unittest.TestCase):
    def test_week_starts_monday(self):
        dates=calendar_dates(date(2026,12,31),date(2026,12,28),'week')
        self.assertEqual(dates[0],date(2026,12,28))
        self.assertEqual(dates[-1],date(2027,1,3))
    def test_today_default(self):
        self.assertEqual(calendar_dates(None,date(2026,12,28),'day'),[date(2026,12,28)])
    def test_bad_view_and_date(self):
        for day,view in [(date(1900,1,1),'day'),(date(2026,12,28),'month')]:
            with self.assertRaises(ValueError): calendar_dates(day,day,view)
    def test_timezone_required(self):
        with self.assertRaises(ValueError): aware_time('2026-12-28T12:00:00')
        self.assertEqual(aware_time('2026-12-28T12:00:00+01:00'),datetime(2026,12,28,11,tzinfo=timezone.utc))
