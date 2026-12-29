import os
import unittest
from datetime import date,timedelta
import test_postgres_dashboard as fixture

@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS')=='1','PostgreSQL tests disabled')
class TestPostgresSchedulePublication(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.working_hours_admin import WorkingHoursAdminService
        fixture.TestPostgresDashboard.setUp(self)
        self.hours=WorkingHoursAdminService(self.factory,clock=lambda:self.now)
        self.scope=(self.owner_token,self.a,self.s1)
        self.week=date(2026,12,28)
    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()
        super().tearDownClass()
    def mode(self,manual,expected):
        return self.hours.publication(*self.scope,{'action':'mode','manual':manual,'expected_manual':expected})
    def publish(self,week):
        return self.hours.publication(*self.scope,{'action':'publish','week':week.isoformat()})
    def slots(self,day):
        from repositories.postgres import ServiceRepository
        from services.postgres.booking.booking_service import BookingService
        with self.factory.begin() as s:
            repo=ServiceRepository(s)
            service=repo.list_by_salon(self.a,self.s1)[0]
            for e in (self.e1,self.e2):
                repo.assign_to_employee(tenant_id=self.a,salon_id=self.s1,employee_id=e,service_id=service.id)
            return BookingService(s,clock=lambda:self.now).availability_service.get_available_slots(tenant_id=self.a,salon_id=self.s1,service_id=service.id,start_date=day,now=self.now,packed=True)
    def test_manual_gate_for_all_employees(self):
        self.assertTrue(self.slots(self.week))
        self.mode(True,False)
        self.assertEqual(self.slots(self.week),[])
        self.assertEqual(self.slots(self.week+timedelta(days=7)),[])
        self.publish(self.week+timedelta(days=7))
        self.assertEqual(self.slots(self.week),[])
        self.assertEqual({s.employee_id for s in self.slots(self.week+timedelta(days=7))},{self.e1,self.e2})
        self.publish(self.week+timedelta(days=7))
        self.mode(False,True)
        self.assertTrue(self.slots(self.week))
        self.mode(True,False)
        self.assertEqual(self.slots(self.week+timedelta(days=7)),[])
    def test_existing_bookings_and_dashboard(self):
        from services.postgres.admin.dashboard_service import DashboardService
        from services.postgres.admin.calendar_service import CalendarService
        self.mode(True,False)
        dash=DashboardService(self.factory,clock=lambda:self.now).overview(*self.scope)
        self.assertEqual(dash['counts']['confirmed'],2)
        self.assertEqual(dash['remaining_free_minutes'],0)
        self.assertFalse(dash['next_week_published'])
        cal=CalendarService(self.factory,clock=lambda:self.now).overview(*self.scope,None,self.week,'day')
        self.assertFalse(cal['days'][0]['published'])
        self.assertEqual(len(cal['days'][0]['appointments']),2)
        self.publish(self.week)
        self.assertTrue(DashboardService(self.factory,clock=lambda:self.now).overview(*self.scope)['schedule_published'])
    def test_authorization_and_dates(self):
        from services.auth.authorization_service import AccessDenied
        from services.postgres.admin.working_hours_admin import ScheduleConflict
        with self.assertRaises(AccessDenied):self.hours.publication(self.worker_token,self.a,self.s1,{'action':'mode','manual':True,'expected_manual':False})
        with self.assertRaises(AccessDenied):self.hours.publication(self.owner_token,self.b,self.s2,{'action':'mode','manual':True,'expected_manual':False})
        self.mode(True,False)
        with self.assertRaises(ScheduleConflict):self.mode(False,False)
        for day in (self.week-timedelta(days=7),self.week+timedelta(days=1)):
            with self.assertRaises(ValueError):self.publish(day)
    def test_stale_offer_rejected_at_booking(self):
        from models import Appointment
        from sqlalchemy import select
        from services.postgres.booking.booking_service import BookingService
        from services.postgres.booking.exceptions import SlotUnavailableError
        slot=self.slots(self.week)[0]
        self.mode(True,False)
        with self.factory.begin() as s:
            customer=s.scalar(select(Appointment.customer_id).where(Appointment.salon_id==self.s1).limit(1))
            with self.assertRaises(SlotUnavailableError):
                BookingService(s,clock=lambda:self.now).book(tenant_id=self.a,salon_id=self.s1,employee_id=slot.employee_id,service_id=slot.service_id,customer_id=customer,starts_at=slot.starts_at,source='admin',expected_slot=slot)
