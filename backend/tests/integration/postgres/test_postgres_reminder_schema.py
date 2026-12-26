import os
import unittest
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1",
                     "PostgreSQL integration tests are disabled")
class TestReminderSchema(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        from repositories.postgres import TenantRepository, SalonRepository
        self.session = SessionLocal()
        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)
        self.assertEqual(self.session.execute(text("SELECT current_database()")).scalar_one(),
                         "reservix_dev")
        self.tenant = TenantRepository(self.session).create(name="Reminder schema test")
        self.salon = SalonRepository(self.session).create(
            tenant_id=self.tenant.id, name="Reminder Salon", city="Mostar",
            country="BA", currency="BAM", timezone="Europe/Sarajevo")

    def test_settings_default_off(self):
        from models.reminder import SalonReminderSettings
        row = SalonReminderSettings(salon_id=self.salon.id)
        self.session.add(row)
        self.session.flush()
        self.session.refresh(row)
        self.assertFalse(row.enabled)
        self.assertEqual(row.lead_minutes, 1440)

    def test_invalid_lead_rejected_by_database(self):
        from sqlalchemy.exc import IntegrityError
        from models.reminder import SalonReminderSettings
        with self.assertRaises(IntegrityError):
            with self.session.begin_nested():
                self.session.add(SalonReminderSettings(salon_id=self.salon.id,
                                                       lead_minutes=59))
                self.session.flush()

    def test_ledger_unique_and_survives_outbox_cleanup(self):
        from sqlalchemy.exc import IntegrityError
        from models.reminder import AppointmentReminder
        from repositories.postgres import (ChannelRepository, EmployeeRepository,
                                           ServiceRepository, ScheduleRepository)
        from repositories.postgres.outbox_repository import OutboxRepository
        from services.postgres import CustomerService
        now = datetime(2027, 1, 18, 8, 45, tzinfo=ZoneInfo("Europe/Sarajevo"))
        scope = dict(tenant_id=self.tenant.id, salon_id=self.salon.id)
        employee = EmployeeRepository(self.session).create(**scope, name="Marko")
        services = ServiceRepository(self.session)
        service = services.create(**scope, name="Šišanje", duration_minutes=30,
                                  price=Decimal("20.00"))
        services.assign_to_employee(**scope, employee_id=employee.id, service_id=service.id)
        ScheduleRepository(self.session).replace_working_hours(
            **scope, employee_id=employee.id, day_of_week=0, intervals=[(time(9), time(16))])
        channels = ChannelRepository(self.session)
        channel = channels.create(name="Reminder Dedicated", provider="whapi",
                                  provider_channel_id=f"reminder-test-{uuid4()}",
                                  phone_number="+38763000001", credential_ref="test-secret",
                                  channel_type="dedicated", status="active")
        channels.link_salon(**scope, channel_id=channel.id)
        customers = CustomerService(self.session, clock=lambda: now)
        slots = customers.booking_service.availability_service.get_available_slots(
            **scope, service_id=service.id, employee_id=employee.id,
            start_date=now.date(), now=now)
        self.assertTrue(slots)
        appointment = customers.book_for_sender(
            **scope, channel_id=channel.id, sender_type="phone", sender="+38763123456",
            expected_slot=slots[0], full_name="Ivan Marić")
        # Schema test only: no provider is invoked. Scheduling policy is tested separately.
        outbox = OutboxRepository(self.session).enqueue(
            channel_id=channel.id, inbound_message_id=f"reminder-test-{uuid4()}",
            recipient_type="phone", recipient_value="+38763123456", text="Test reminder",
            allow_numeric_selection=False)
        data = dict(appointment_id=appointment.id, channel_id=channel.id,
                    outbox_message_id=outbox.id, due_at=now - timedelta(minutes=1))
        row = AppointmentReminder(**data)
        self.session.add(row)
        self.session.flush()
        self.session.expunge(row)
        with self.assertRaises(IntegrityError):
            with self.session.begin_nested():
                self.session.add(AppointmentReminder(**(data | {"outbox_message_id": None})))
                self.session.flush()
        self.session.delete(outbox)
        self.session.flush()
        row = self.session.get(AppointmentReminder, appointment.id)
        self.assertIsNotNone(row)
        self.assertIsNone(row.outbox_message_id)
