import os, unittest
from datetime import timedelta, date
import test_postgres_dashboard as fixture

@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS')=='1','PostgreSQL tests disabled')
class TestPostgresAnalytics(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.analytics_service import AnalyticsService
        fixture.TestPostgresDashboard.setUp(self)
        self.service=AnalyticsService(self.factory,clock=lambda:self.now)
        self.scope=(self.owner_token,self.a,self.s1)
    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose();super().tearDownClass()
    def test_counts_scope_and_duration(self):
        r=self.service.overview(*self.scope)
        self.assertEqual(r['total'],2);self.assertEqual(r['counts']['confirmed'],2)
        self.assertEqual(r['booked_minutes'],60);self.assertEqual(r['completed_values'],[])
        self.assertEqual(r['unique_customers'],1);self.assertEqual(len(r['employees']),2)
    def test_completed_value_and_missing_price(self):
        from sqlalchemy import select
        from models import Appointment
        with self.factory.begin() as s:
            rows=list(s.scalars(select(Appointment).where(Appointment.salon_id==self.s1).order_by(Appointment.id)))
            for row in rows:row.status='completed'
            rows[0].price=None
        r=self.service.overview(*self.scope)
        self.assertEqual(r['counts']['completed'],2);self.assertEqual(r['completed_minutes'],60)
        self.assertEqual(r['unpriced_completed'],1);self.assertEqual(r['completed_values'],[{'currency':'BAM','amount':'20.50'}])
    def test_local_day_boundary(self):
        from sqlalchemy import select
        from models import Appointment
        with self.factory.begin() as s:
            row=s.scalar(select(Appointment).where(Appointment.salon_id==self.s1).limit(1))
            row.starts_at=self.now.replace(hour=23,minute=0)-timedelta(days=1);row.ends_at=row.starts_at+timedelta(minutes=30)
        d=self.now.date();r=self.service.overview(*self.scope,'custom',d,d)
        self.assertEqual(r['total'],2)
        previous=d-timedelta(days=1)
        self.assertEqual(self.service.overview(*self.scope,'custom',previous,previous)['total'],0)
    def test_access_and_range(self):
        from services.auth.authorization_service import AccessDenied,AuthenticationRequired
        for scope in [(self.worker_token,self.a,self.s1),(self.owner_token,self.b,self.s2)]:
            with self.assertRaises(AccessDenied):self.service.overview(*scope)
        with self.assertRaises(AuthenticationRequired):self.service.overview(None,self.a,self.s1)
        with self.assertRaises(ValueError):self.service.overview(*self.scope,'custom',date(2020,1,1),date(2027,1,1))
