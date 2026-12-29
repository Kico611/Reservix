import unittest
from datetime import date,time
from types import SimpleNamespace
from services.postgres.booking.working_hours_policy import parse_intervals,encode_intervals,parse_week,local_override_intervals,monday

class TestWorkingHoursPolicy(unittest.TestCase):
    def test_sorted_split(self):
        rows=parse_intervals([['13:00','17:00'],['08:00','12:00']])
        self.assertEqual(encode_intervals(rows),[['08:00','12:00'],['13:00','17:00']])
    def test_reject_invalid(self):
        for rows in ([['08:00','07:00']],[['08:00','12:00'],['11:00','14:00']],[['25:00','26:00']],None,[['09:00','17:00+01:00']]):
            with self.subTest(rows=rows),self.assertRaises(ValueError):parse_intervals(rows)
    def test_inherit_vs_day_off(self):
        rows=parse_week([None,[],None,None,None,None,None],allow_inherit=True)
        self.assertIsNone(rows[0]);self.assertEqual(rows[1],[])
        with self.assertRaises(ValueError):parse_week([None]*7,allow_inherit=False)
    def test_legacy_and_multi_override(self):
        r=SimpleNamespace(is_day_off=False,start_time=time(8),end_time=time(12))
        self.assertEqual(local_override_intervals(r),[(time(8),time(12))]);r.extra_intervals=[['13:00','17:00']]
        self.assertEqual(local_override_intervals(r),[(time(8),time(12)),(time(13),time(17))]);r.is_day_off=True
        self.assertEqual(local_override_intervals(r),[])
    def test_monday(self):self.assertEqual(monday(date(2027,1,3)),date(2026,12,28))
