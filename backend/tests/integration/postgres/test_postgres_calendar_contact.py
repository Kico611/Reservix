import os
import unittest
from uuid import uuid4
import test_postgres_dashboard as fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresCalendarContact(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.calendar_service import CalendarService
        fixture.TestPostgresDashboard.setUp(self)
        self.calendar = CalendarService(self.factory, clock=lambda: self.now)
        self.phone = '+38763123456'
        from sqlalchemy import select
        from models import Appointment, Customer
        from repositories.postgres import ChannelRepository
        with self.factory.begin() as s:
            appointment = s.scalar(select(Appointment).where(
                Appointment.salon_id == self.s1, Appointment.employee_id == self.e1))
            customer = s.get(Customer, appointment.customer_id)
            customer.phone_number = self.phone
            channels = ChannelRepository(s)
            channel = channels.create(name='Calendar contact test', provider='whapi',
                provider_channel_id=uuid4().hex, phone_number=f'+387{uuid4().int % 10**9:09d}',
                credential_ref='env:CALENDAR_TEST', channel_type='dedicated', status='active')
            channels.link_salon(tenant_id=self.a, salon_id=self.s1, channel_id=channel.id)
            appointment.channel_id = channel.id
            appointment.source = 'whatsapp'
            s.flush()
            self.appointment_id = str(appointment.id)
            self.customer_id = customer.id

    def appointments(self, token, employee=None):
        return self.calendar.overview(token, self.a, self.s1, employee, self.now.date(), 'day')['days'][0]['appointments']

    def test_owner_and_own_employee_contact(self):
        owner = self.appointments(self.owner_token)
        whatsapp = next(a for a in owner if a['id'] == self.appointment_id)
        self.assertEqual(whatsapp['customer_phone'], self.phone)
        self.assertTrue(all(a['customer_phone'] is None for a in owner if a['source'] != 'whatsapp'))
        worker = self.appointments(self.worker_token, self.e1)
        self.assertEqual(len(worker), 1)
        self.assertEqual(worker[0]['customer_phone'], self.phone)

    def test_missing_phone_and_cancelled_reservation(self):
        from uuid import UUID
        from models import Customer
        self.calendar.status(self.owner_token, self.a, self.s1, UUID(self.appointment_id), 'cancelled')
        row = next(a for a in self.appointments(self.owner_token) if a['id'] == self.appointment_id)
        self.assertEqual(row['status'], 'cancelled')
        self.assertEqual(row['customer_phone'], self.phone)
        with self.factory.begin() as s:
            s.get(Customer, self.customer_id).phone_number = None
        row = next(a for a in self.appointments(self.owner_token) if a['id'] == self.appointment_id)
        self.assertIsNone(row['customer_phone'])
