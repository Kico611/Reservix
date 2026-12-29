import os
import unittest
from datetime import date,timedelta
import test_postgres_dashboard as fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS')=='1','PostgreSQL tests disabled')
class TestPostgresWorkingHours(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.working_hours_admin import WorkingHoursAdminService
        fixture.TestPostgresDashboard.setUp(self)
        self.service=WorkingHoursAdminService(self.factory,clock=lambda:self.now)
        self.scope=(self.owner_token,self.a,self.s1,self.e1)
        self.monday=date(2026,12,28)
    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()
        super().tearDownClass()
    def overview(self,day=None):return self.service.overview(*self.scope,day or self.monday)
    def save(self,mode,schedule,day=None,version=None):
        row=self.overview(day)
        return self.service.save(*self.scope,{'mode':mode,'week':row['week'],'version':version or row['version'],'schedule':schedule})
    def test_default_and_specific_week(self):
        self.assertEqual(self.overview()['standard'][0],[['09:00','17:00']])
        self.assertEqual(self.overview()['exceptions'],[None]*7)
        next_week=self.monday+timedelta(days=7)
        self.save('week',[[['12:00','16:00']],[],None,None,None,None,None],next_week)
        self.assertEqual(self.overview(next_week)['exceptions'][:2],[[['12:00','16:00']],[]])
        self.assertEqual(self.overview(next_week+timedelta(days=7))['exceptions'],[None]*7)
        self.save('week',[None]*7,next_week)
        self.assertEqual(self.overview(next_week)['exceptions'],[None]*7)
    def test_split_shift_used_by_booking_calendar_dashboard(self):
        from services.postgres.admin.calendar_service import CalendarService
        from services.postgres.booking.booking_service import BookingService
        from services.postgres.admin.dashboard_service import DashboardService
        from repositories.postgres import ServiceRepository
        from zoneinfo import ZoneInfo
        rows=[[['09:00','12:00'],['14:00','17:00']]]+[None]*6
        self.save('week',rows)
        self.assertEqual(self.overview()['exceptions'][0],rows[0])
        with self.factory.begin() as session:
            repo=ServiceRepository(session)
            service=repo.list_by_salon(self.a,self.s1)[0]
            repo.assign_to_employee(tenant_id=self.a,salon_id=self.s1,employee_id=self.e1,service_id=service.id)
            slots=BookingService(session,clock=lambda:self.now).availability_service.get_available_slots(
                tenant_id=self.a,salon_id=self.s1,employee_id=self.e1,service_id=service.id,start_date=self.monday,now=self.now,packed=True)
            self.assertTrue(slots)
            zone=ZoneInfo('Europe/Sarajevo')
            self.assertTrue(all(s.ends_at.astimezone(zone).hour<=12 or s.starts_at.astimezone(zone).hour>=14 for s in slots))
            self.assertTrue(any(s.starts_at.astimezone(zone).hour>=14 for s in slots))
        cal=CalendarService(self.factory,clock=lambda:self.now).overview(self.owner_token,self.a,self.s1,self.e1,self.monday,'day')
        self.assertEqual(len(cal['days'][0]['shifts'][0]['intervals']),2)
        dash=DashboardService(self.factory,clock=lambda:self.now).overview(self.owner_token,self.a,self.s1,self.e1)
        self.assertEqual(dash['capacity_minutes'],360)
    def test_conflicts_rollback(self):
        from services.postgres.admin.working_hours_admin import ScheduleConflict
        before=self.overview()
        for mode,rows in [('week',[[]]+[None]*6),('standard',[[]]*7)]:
            with self.assertRaises(ScheduleConflict) as ctx:self.save(mode,rows)
            self.assertTrue(ctx.exception.conflicts)
            self.assertEqual(self.overview(),before)
    def test_standard_change_respects_exception_and_stale(self):
        from services.postgres.admin.working_hours_admin import ScheduleConflict
        before=self.overview()['version']
        self.save('week',[[['09:00','17:00']]]+[None]*6)
        self.save('standard',[[['13:00','17:00']]]+[[]]*6)
        self.assertEqual(self.overview()['standard'][0],[['13:00','17:00']])
        with self.assertRaises(ScheduleConflict):self.save('week',[None]*7)
        with self.assertRaises(ScheduleConflict):self.save('standard',[[]]*7,version=before)
    def test_authorization(self):
        from services.auth.authorization_service import AccessDenied,AuthenticationRequired
        r=self.service.overview(self.worker_token,self.a,self.s1,self.e1,self.monday)
        self.assertFalse(r['can_manage']);self.assertEqual([x['id'] for x in r['employees']],[str(self.e1)])
        for token,tid,sid,eid in [(self.worker_token,self.a,self.s1,self.e2),(self.worker_token,self.a,self.s1,None),(self.owner_token,self.b,self.s2,self.e3)]:
            with self.assertRaises(AccessDenied):self.service.overview(token,tid,sid,eid,self.monday)
        with self.assertRaises(AccessDenied):self.service.save(self.worker_token,self.a,self.s1,self.e1,{'mode':'standard','week':r['week'],'version':r['version'],'schedule':[[]]*7})
        with self.assertRaises(AuthenticationRequired):self.service.overview(None,self.a,self.s1,self.e1,self.monday)
    def test_past_day_read_only(self):
        with self.assertRaises(ValueError):self.save('week',[[['09:00','17:00']]]+[None]*6,self.monday-timedelta(days=7))
