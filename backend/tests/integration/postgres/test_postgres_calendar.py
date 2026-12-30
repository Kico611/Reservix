import os
import unittest
from datetime import datetime, timedelta
import test_postgres_dashboard as fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresCalendar(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.calendar_service import CalendarService
        fixture.TestPostgresDashboard.setUp(self)
        self.service = CalendarService(self.factory, clock=lambda:self.now)
        self.day = self.now.date()

    def test_week_owner_and_employee(self):
        owner = self.service.overview(self.owner_token,self.a,self.s1,None,self.day,'week')
        self.assertEqual(len(owner['days']),7)
        self.assertEqual(len(owner['days'][0]['appointments']),2)
        self.assertEqual(len(owner['days'][0]['shifts']),2)
        self.assertTrue(owner['can_manage'])
        worker = self.service.overview(self.worker_token,self.a,self.s1,self.e1,self.day,'day')
        self.assertEqual(len(worker['days'][0]['appointments']),1)
        self.assertFalse(worker['can_manage'])
        self.assertIsNone(worker['days'][0]['appointments'][0]['price'])

    def test_scope_and_mutations_forbidden(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        for args in [(self.owner_token,self.b,self.s2,None),(self.worker_token,self.a,self.s1,None),(self.worker_token,self.a,self.s1,self.e2)]:
            with self.assertRaises(AccessDenied): self.service.overview(*args,self.day,'week')
        with self.assertRaises(AuthenticationRequired): self.service.overview(None,self.a,self.s1,None,self.day,'day')
        catalog = self.service.catalog(self.worker_token,self.a,self.s1)
        self.assertTrue(catalog)
        self.assertTrue(all(e['id']==str(self.e1) for service in catalog for e in service['employees']))
        from uuid import UUID
        other = next(a for a in self.service.overview(self.owner_token,self.a,self.s1,None,self.day,'day')['days'][0]['appointments'] if a['employee_id']==str(self.e2))
        with self.assertRaises(AccessDenied): self.service.status(self.worker_token,self.a,self.s1,UUID(other['id']),'cancelled')

    def test_manual_booking_and_conflict(self):
        from uuid import UUID
        from services.postgres.booking.exceptions import SlotUnavailableError, BookingOfferChangedError
        catalog=self.service.catalog(self.owner_token,self.a,self.s1)
        sid=UUID(catalog[0]['id'])
        slots=self.service.slots(self.owner_token,self.a,self.s1,self.e1,sid,self.day)
        self.assertTrue(slots)
        slot=next(s for s in slots if datetime.fromisoformat(s['starts_at']) > self.now)
        offer={**slot,'customer_name':'Calendar demo','notes':'Test'}
        with self.assertRaises(BookingOfferChangedError):
            self.service.book(self.owner_token,self.a,self.s1,self.e1,sid,{**offer,'price':'0'})
        booked=self.service.book(self.owner_token,self.a,self.s1,self.e1,sid,offer)
        self.assertEqual(booked['status'],'confirmed')
        with self.assertRaises(SlotUnavailableError):
            self.service.book(self.owner_token,self.a,self.s1,self.e1,sid,offer)
        self.assertEqual(self.service.status(self.owner_token,self.a,self.s1,UUID(booked['id']),'cancelled')['status'],'cancelled')

    def test_status_after_end(self):
        from uuid import UUID
        from services.postgres.booking.exceptions import CancellationNotAllowedError
        data=self.service.overview(self.owner_token,self.a,self.s1,None,self.day,'day')
        one,two=[UUID(a['id']) for a in data['days'][0]['appointments']]
        with self.assertRaises(CancellationNotAllowedError): self.service.status(self.owner_token,self.a,self.s1,one,'completed')
        self.now+=timedelta(hours=2)
        self.assertEqual(self.service.status(self.owner_token,self.a,self.s1,one,'completed')['status'],'completed')
        self.assertEqual(self.service.status(self.owner_token,self.a,self.s1,two,'no_show')['status'],'no_show')

    def test_auto_completion_and_no_show_correction(self):
        from datetime import timezone
        from uuid import UUID
        from models import Appointment
        from services.postgres.runtime.appointment_completion_scheduler import complete_due_appointments
        from services.postgres.booking.exceptions import BookingOfferChangedError, CancellationNotAllowedError
        data=self.service.overview(self.owner_token,self.a,self.s1,None,self.day,'day')
        one,two=[UUID(a['id']) for a in data['days'][0]['appointments']]
        cutoff=datetime(1900,1,2,tzinfo=timezone.utc)
        # Move one isolated fixture far into the past so other dev bookings cannot
        # compete for this test batch; everything is rolled back by the fixture.
        with self.factory.begin() as session:
            a=session.get(Appointment,one)
            a.starts_at=cutoff-timedelta(minutes=30);a.ends_at=cutoff
        with self.factory.begin() as session:
            original=session.get(Appointment,one).updated_at.isoformat()
            complete_due_appointments(session,now=cutoff)
        with self.factory() as session:
            self.assertEqual(session.get(Appointment,one).status,'completed')
            self.assertEqual(session.get(Appointment,two).status,'confirmed')
            version=session.get(Appointment,one).updated_at.isoformat()
        self.assertNotEqual(original,version)
        with self.assertRaises(BookingOfferChangedError):
            self.service.status(self.owner_token,self.a,self.s1,one,'no_show',original)
        self.assertEqual(self.service.status(self.owner_token,self.a,self.s1,one,'no_show',version)['status'],'no_show')
        with self.factory.begin() as session:
            complete_due_appointments(session,now=cutoff)
            self.assertEqual(session.get(Appointment,one).status,'no_show')
        self.assertEqual(self.service.status(self.owner_token,self.a,self.s1,one,'completed')['status'],'completed')
        with self.assertRaises(CancellationNotAllowedError):
            self.service.status(self.owner_token,self.a,self.s1,two,'no_show')
        self.service.status(self.owner_token,self.a,self.s1,two,'cancelled')
        with self.factory.begin() as session:
            complete_due_appointments(session,now=self.now+timedelta(days=1))
            self.assertEqual(session.get(Appointment,two).status,'cancelled')
        with self.assertRaises(CancellationNotAllowedError):
            self.service.status(self.owner_token,self.a,self.s1,two,'completed')

