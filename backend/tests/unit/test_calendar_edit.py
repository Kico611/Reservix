import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from services.postgres.admin.calendar_edit_service import block_times, block_window, clean_note, edit_time


class TestCalendarEdit(unittest.TestCase):
    def test_block_local_timezone(self):
        values = dict(start_date='2026-12-28', start_time='12:00', end_date='2026-12-28', end_time='13:00')
        a, b = block_times(values, ZoneInfo('Europe/Sarajevo'))
        self.assertEqual(a, datetime(2026,12,28,11,tzinfo=timezone.utc))
        self.assertEqual(b, datetime(2026,12,28,12,tzinfo=timezone.utc))

    def test_dst_nonexistent_and_ambiguous(self):
        for day in ('2026-03-29','2026-10-25'):
            with self.subTest(day=day), self.assertRaises(ValueError):
                block_times(dict(start_date=day,start_time='02:30',end_date=day,end_time='04:00'),ZoneInfo('Europe/Sarajevo'))

    def test_invalid_interval(self):
        for end_date,end_time in [('2026-12-28','11:00'),('2027-02-01','13:00'),('2026-12-28','12:00')]:
            with self.subTest(end_date=end_date,end_time=end_time),self.assertRaises(ValueError):
                block_times(dict(start_date='2026-12-28',start_time='12:00',end_date=end_date,end_time=end_time),ZoneInfo('Europe/Sarajevo'))

    def test_full_day_absence_dst_and_limit(self):
        zone = ZoneInfo('Europe/Sarajevo')
        data = dict(block_type='vacation', start_date='2026-10-01', start_time='00:00',
                    end_date='2026-11-01', end_time='00:00')
        start, end = block_times(data, zone)
        self.assertEqual(start, datetime(2026,9,30,22,tzinfo=timezone.utc))
        self.assertEqual(end, datetime(2026,10,31,23,tzinfo=timezone.utc))
        with self.assertRaises(ValueError):
            block_times({**data, 'end_date':'2026-11-02'}, zone)

    def test_today_full_day_only_blocks_remaining_time(self):
        zone = ZoneInfo('Europe/Sarajevo')
        now = datetime(2026,12,28,9,15,tzinfo=timezone.utc)
        data = dict(block_type='sick_leave',start_date='2026-12-28',start_time='00:00',
                    end_date='2026-12-29',end_time='00:00')
        self.assertEqual(block_window(data,zone,now), (now,datetime(2026,12,28,23,tzinfo=timezone.utc)))
        with self.assertRaises(ValueError):
            block_window({**data,'start_date':'2026-12-27'},zone,now)
        with self.assertRaises(ValueError):
            block_window({**data,'block_type':'break'},zone,now)

    def test_note_validation(self):
        self.assertEqual(clean_note('  test  '),'test')
        self.assertIsNone(clean_note('  '))
        for value in ('x'*501,'a\x00b'):
            with self.assertRaises(ValueError): clean_note(value)

    def test_aware_version(self):
        self.assertEqual(edit_time('2026-12-28T12:00:00+01:00'),datetime(2026,12,28,11,tzinfo=timezone.utc))
        with self.assertRaises(ValueError): edit_time('2026-12-28T12:00:00')
