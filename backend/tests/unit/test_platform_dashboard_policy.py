import unittest
from datetime import datetime, timedelta, timezone
from services.postgres.admin.platform_dashboard_policy import day_window, fresh, runtime_status, health_status


class TestPlatformDashboardPolicy(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 23, 30, tzinfo=timezone.utc)

    def test_local_dates_and_daylight_saving(self):
        days, start, end = day_window(self.now)
        self.assertEqual(str(days[-1]), '2027-01-02')
        self.assertEqual(len(days), 7)
        self.assertEqual(start.hour, 0)
        self.assertEqual(end.hour, 0)
        _, start, end = day_window(datetime(2026, 3, 30, 12, tzinfo=timezone.utc))
        self.assertEqual((end.astimezone(timezone.utc)-start.astimezone(timezone.utc)).total_seconds(), 7*86400-3600)

    def test_runtime_freshness(self):
        self.assertEqual(runtime_status(None,self.now),'untracked')
        self.assertEqual(runtime_status({'status':'running','last_tick_at':self.now.isoformat()},self.now),'running')
        self.assertEqual(runtime_status({'status':'running','last_tick_at':(self.now-timedelta(seconds=31)).isoformat()},self.now),'stale')
        self.assertEqual(runtime_status({'status':'worker_error'},self.now),'worker_error')
        self.assertFalse(fresh('not a time',self.now,30))
        self.assertFalse(fresh('2027-01-01T23:30:00',self.now,30))
        self.assertFalse(fresh(self.now+timedelta(seconds=1),self.now,30))

    def test_health_is_not_administrative_status(self):
        self.assertEqual(health_status('AUTH',None,self.now),'unverified')
        self.assertEqual(health_status('AUTH',self.now-timedelta(minutes=11),self.now),'unverified')
        self.assertEqual(health_status('AUTH',self.now,self.now),'authorized')
        self.assertEqual(health_status('AUTH',self.now,self.now,'health_error'),'unhealthy')
        self.assertEqual(health_status('QR',self.now,self.now),'unhealthy')
