import os
import unittest
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL integration tests are disabled')
class TestReminderService(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        from repositories.postgres import (TenantRepository, SalonRepository, ChannelRepository,
                                           EmployeeRepository, ServiceRepository, ScheduleRepository)
        from models.reminder import SalonReminderSettings
        from services.postgres import CustomerService
        from services.postgres.messaging.reminder_service import ReminderService
        self.session = SessionLocal()
        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)
        self.assertEqual(self.session.execute(text('SELECT current_database()')).scalar_one(), 'reservix_dev')
        tenant = TenantRepository(self.session).create(name='Reminder preview test')
        salon = SalonRepository(self.session).create(tenant_id=tenant.id, name='Barber Studio',
                    city='Mostar', country='BA', currency='BAM', timezone='Europe/Sarajevo')
        self.scope = dict(tenant_id=tenant.id, salon_id=salon.id)
        self.channels = ChannelRepository(self.session)
        self.channel = self.make_channel('dedicated')
        self.shared = self.make_channel('shared')
        employee = EmployeeRepository(self.session).create(**self.scope, name='Marko')
        services = ServiceRepository(self.session)
        service = services.create(**self.scope, name='Šišanje', duration_minutes=30, price=Decimal('20.00'))
        services.assign_to_employee(**self.scope, employee_id=employee.id, service_id=service.id)
        ScheduleRepository(self.session).replace_working_hours(**self.scope, employee_id=employee.id,
                         day_of_week=0, intervals=[(time(9), time(16))])
        starts = datetime(2027, 1, 18, 9, tzinfo=ZoneInfo('Europe/Sarajevo'))
        self.now = starts - timedelta(days=1)
        customers = CustomerService(self.session, clock=lambda: self.now - timedelta(days=1))
        slots = customers.booking_service.availability_service.get_available_slots(**self.scope,
            service_id=service.id, employee_id=employee.id, start_date=starts.date(),
            now=self.now - timedelta(days=1))
        self.assertTrue(slots)
        self.appointment = customers.book_for_sender(**self.scope, channel_id=self.channel.id,
            sender_type='phone', sender='+38763123456', expected_slot=slots[0], full_name='Ivan Marić')
        # Set fixture timestamp independently of the real DB wall clock.
        from models import Appointment
        row = self.session.get(Appointment, self.appointment.id)
        row.created_at = self.now - timedelta(days=1)
        self.row = row
        self.settings = SalonReminderSettings(salon_id=salon.id, enabled=True, lead_minutes=1440)
        self.session.add(self.settings)
        self.session.flush()
        self.service = ReminderService(self.session)

    def make_channel(self, kind):
        channel = self.channels.create(name='Reminder test ' + kind, provider='whapi',
            provider_channel_id=f'reminder-preview-{uuid4()}',
            phone_number=f'+3876{uuid4().int % 10000000:07d}', credential_ref='test-secret',
            channel_type=kind, status='active')
        self.channels.link_salon(**self.scope, channel_id=channel.id)
        return channel

    def preview(self, **changes):
        self.session.flush()
        return self.service.preview_due(**(dict(channel_id=self.channel.id, now=self.now) | changes))

    def test_due_preview_no_writes(self):
        from sqlalchemy import func, select
        from models.reminder import AppointmentReminder
        from models.outbound_message import OutboundMessage
        def counts():
            return tuple(self.session.scalar(select(func.count()).select_from(model))
                         for model in (AppointmentReminder, OutboundMessage))
        before = counts()
        reminders = self.preview()
        self.assertEqual(len(reminders), 1)
        preview = reminders[0]
        self.assertEqual(preview.appointment_id, self.appointment.id)
        self.assertEqual(preview.recipient_value, '+38763123456')
        self.assertEqual(preview.due_at, self.now)
        self.assertIn('*09:00*', preview.text)
        self.assertEqual(reminders, self.preview())
        self.assertEqual(counts(), before)

    def test_shared_with_one_salon_is_excluded(self):
        self.row.channel_id = self.shared.id
        self.assertEqual(self.preview(channel_id=self.shared.id), [])

    def test_disabled_and_inactive_channel(self):
        self.settings.enabled = False
        self.assertEqual(self.preview(), [])
        self.settings.enabled = True
        self.channels.set_status(self.channel.id, 'inactive')
        self.assertEqual(self.preview(), [])

    def test_cancelled(self):
        self.row.status = 'cancelled'
        self.row.cancelled_at = self.now
        self.assertEqual(self.preview(), [])

    def test_late_and_outside_window(self):
        self.assertEqual(self.preview(now=self.now - timedelta(seconds=1)), [])
        self.assertEqual(self.preview(now=self.now + timedelta(minutes=16)), [])
        self.row.created_at = self.now + timedelta(seconds=1)
        self.assertEqual(self.preview(now=self.now + timedelta(minutes=1)), [])

    def test_ledger_excludes_already_prepared_reminder(self):
        from models.reminder import AppointmentReminder
        self.session.add(AppointmentReminder(appointment_id=self.appointment.id,
            channel_id=self.channel.id, due_at=self.now, outbox_message_id=None))
        self.assertEqual(self.preview(), [])

    def test_missing_original_identity(self):
        from sqlalchemy import delete
        from models import CustomerIdentity
        self.session.execute(delete(CustomerIdentity).where(
            CustomerIdentity.channel_id == self.channel.id,
            CustomerIdentity.customer_id == self.row.customer_id,
            CustomerIdentity.tenant_id == self.row.tenant_id))
        self.assertEqual(self.preview(), [])

    def enqueue(self, **changes):
        from services.postgres.messaging.reminder_queue import ReminderQueue
        self.session.flush()
        return ReminderQueue(self.session).enqueue_due(**(dict(channel_id=self.channel.id,
                                                               now=self.now) | changes))

    def claim_reminder(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        ids = self.enqueue()
        self.assertEqual(len(ids), 1)
        claim = OutboxDispatchRepository(self.session).claim_next(channel_id=self.channel.id)
        self.assertIsNotNone(claim)
        self.assertEqual(claim.id, ids[0])
        return claim

    def guard(self, claim, **changes):
        from services.postgres.messaging.reminder_queue import ReminderQueue
        self.session.flush()
        return ReminderQueue(self.session).can_dispatch(claim, **(dict(now=self.now) | changes))

    def test_enqueue_and_ledger_atomic_dedup(self):
        from models.outbound_message import OutboundMessage
        from models.reminder import AppointmentReminder
        ids = self.enqueue()
        self.assertEqual(len(ids), 1)
        row = self.session.get(OutboundMessage, ids[0])
        ledger = self.session.get(AppointmentReminder, self.appointment.id)
        self.assertEqual(ledger.outbox_message_id, row.id)
        self.assertEqual(ledger.due_at, self.now)
        self.assertEqual(row.status, 'pending')
        self.assertEqual(row.payload['reminder_appointment_id'], str(self.appointment.id))
        self.assertEqual(row.payload['options'], [])
        self.assertEqual(row.recipient_value, '+38763123456')
        self.assertEqual(self.enqueue(), [])
        self.assertEqual(self.preview(), [])

    def test_queue_shared_never_enqueues(self):
        self.row.channel_id = self.shared.id
        self.assertEqual(self.enqueue(channel_id=self.shared.id), [])

    def test_queue_rollback_removes_both(self):
        from models.outbound_message import OutboundMessage
        from models.reminder import AppointmentReminder
        savepoint = self.session.begin_nested()
        ids = self.enqueue()
        self.assertEqual(len(ids), 1)
        savepoint.rollback()
        self.assertIsNone(self.session.get(OutboundMessage, ids[0]))
        self.assertIsNone(self.session.get(AppointmentReminder, self.appointment.id))
        self.assertEqual(len(self.enqueue()), 1)

    def test_guard_cancelled_after_enqueue(self):
        claim = self.claim_reminder()
        self.assertTrue(self.guard(claim))
        self.row.status = 'cancelled'
        self.row.cancelled_at = self.now
        self.assertFalse(self.guard(claim))

    def test_guard_disabled_or_expired(self):
        claim = self.claim_reminder()
        self.assertTrue(self.guard(claim))
        self.settings.enabled = False
        self.assertFalse(self.guard(claim))
        self.settings.enabled = True
        self.assertFalse(self.guard(claim, now=self.now + timedelta(minutes=16)))
        self.assertTrue(self.guard(claim))
        self.channels.set_status(self.channel.id, 'inactive')
        self.assertFalse(self.guard(claim))

    def test_guard_missing_identity_or_ledger(self):
        from sqlalchemy import delete
        from models import CustomerIdentity
        from models.reminder import AppointmentReminder
        claim = self.claim_reminder()
        self.assertTrue(self.guard(claim))
        savepoint = self.session.begin_nested()
        self.session.execute(delete(CustomerIdentity).where(
            CustomerIdentity.channel_id == self.channel.id,
            CustomerIdentity.customer_id == self.row.customer_id,
            CustomerIdentity.tenant_id == self.row.tenant_id))
        self.assertFalse(self.guard(claim))
        savepoint.rollback()
        self.assertTrue(self.guard(claim))
        self.session.execute(delete(AppointmentReminder).where(
            AppointmentReminder.appointment_id == self.appointment.id))
        self.assertFalse(self.guard(claim))

    def test_guard_stale_claim(self):
        from dataclasses import replace
        claim = self.claim_reminder()
        self.assertTrue(self.guard(claim))
        self.assertFalse(self.guard(replace(claim, token=uuid4())))

    def test_guard_unknown_delivery_not_reenqueued(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        claim = self.claim_reminder()
        self.assertTrue(OutboxDispatchRepository(self.session).mark_unknown(claim, 'test_unknown'))
        self.assertFalse(self.guard(claim))
        self.assertEqual(self.enqueue(), [])
