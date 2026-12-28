import unittest
from datetime import datetime, date, time, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from services.postgres.admin.dashboard_metrics import day_bounds, working_intervals, capacity, subtract


def t(hour, minute=0):
    return datetime(2026, 12, 28, hour, minute, tzinfo=timezone.utc)


class TestDashboardMetrics(unittest.TestCase):
    def test_overlap_and_clipping(self):
        total, busy, remaining = capacity([(t(8),t(16))], [(t(7),t(9)),(t(12),t(13)),(t(12,30),t(14))],
                                            [(t(8),t(10)),(t(10),t(11)),(t(15),t(17))],t(11,30))
        self.assertEqual((total,busy,remaining),(5*3600,3*3600,90*60))

    def test_no_capacity(self):
        self.assertEqual(capacity([],[],[],t(8)),(0,0,0))

    def test_past_shift(self):
        self.assertEqual(capacity([(t(8),t(9))],[],[],t(10)),(3600,0,0))

    def test_override_and_multiple_shifts(self):
        zone=ZoneInfo('Europe/Sarajevo'); day=date(2026,12,28)
        weekly=[SimpleNamespace(start_time=time(9),end_time=time(12)),SimpleNamespace(start_time=time(13),end_time=time(17))]
        self.assertEqual(working_intervals(day,zone,weekly,None),[(t(8),t(11)),(t(12),t(16))])
        self.assertEqual(working_intervals(day,zone,weekly,SimpleNamespace(is_day_off=True)),[])
        self.assertEqual(working_intervals(day,zone,weekly,SimpleNamespace(is_day_off=False,start_time=time(10),end_time=time(11))),[(t(9),t(10))])

    def test_dst_day_bounds(self):
        zone=ZoneInfo('Europe/Sarajevo')
        a,b=day_bounds(date(2026,3,29),zone); self.assertEqual((b-a).total_seconds(),23*3600)
        a,b=day_bounds(date(2026,10,25),zone); self.assertEqual((b-a).total_seconds(),25*3600)

    def test_overlapping_reservations_are_not_double_counted(self):
        self.assertEqual(capacity([(t(8),t(12))],[],[(t(8),t(10)),(t(9),t(11))],t(8)),(14400,10800,3600))
