"""Real concurrent transactions. Never start a sender/worker for these fixtures."""
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, time
from decimal import Decimal
from threading import Barrier
from uuid import uuid4
from zoneinfo import ZoneInfo


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1",
                     "PostgreSQL integration tests are disabled")
class TestPostgresConcurrency(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import event, text
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from repositories.postgres import (
            TenantRepository, SalonRepository, EmployeeRepository,
            ServiceRepository, ScheduleRepository, ChannelRepository,
        )
        from integrations.whatsapp.v2.contracts import ChannelConfig
        from services.postgres.messaging.conversation_message_handler import ConversationMessageHandler
        from services.postgres.messaging.webhook_processor import WebhookProcessor

        url = engine.url
        if (url.get_backend_name() != "postgresql"
                or url.host not in {"localhost", "127.0.0.1", "::1"}
                or url.database != "reservix_dev"):
            self.fail("Concurrency tests require local PostgreSQL reservix_dev")

        self.factory = sessionmaker(bind=engine, autoflush=False,
                                    expire_on_commit=False)

        # Limit lock waits so regressions do not leave tests waiting indefinitely.
        @event.listens_for(self.factory, "after_begin")
        def set_timeouts(session, transaction, connection):
            if not transaction.nested:
                connection.execute(text("SET LOCAL lock_timeout = '15s'"))
                connection.execute(text("SET LOCAL statement_timeout = '25s'"))

        self.now = datetime(2027, 1, 18, 8, 45,
                            tzinfo=ZoneInfo("Europe/Sarajevo"))
        self.sender = "+38763123456"
        fixture_id = uuid4().hex
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text("SELECT current_database()")),
                             "reservix_dev")
            tenant = TenantRepository(session).create(name=f"Concurrency {fixture_id}")
            salon = SalonRepository(session).create(
                tenant_id=tenant.id, name=f"Concurrency Salon {fixture_id}",
                city="Mostar", country="BA", currency="BAM",
                timezone="Europe/Sarajevo",
            )
            employee = EmployeeRepository(session).create(
                tenant_id=tenant.id, salon_id=salon.id, name="Marko",
            )
            services = ServiceRepository(session)
            service = services.create(
                tenant_id=tenant.id, salon_id=salon.id, name="Šišanje",
                duration_minutes=30, price=Decimal("20.00"),
            )
            services.assign_to_employee(
                tenant_id=tenant.id, salon_id=salon.id,
                employee_id=employee.id, service_id=service.id,
            )
            ScheduleRepository(session).replace_working_hours(
                tenant_id=tenant.id, salon_id=salon.id, employee_id=employee.id,
                day_of_week=0, intervals=[(time(9), time(16))],
            )
            channels = ChannelRepository(session)
            channel = channels.create(
                name=f"Concurrency {fixture_id}", provider="whapi",
                provider_channel_id=f"concurrency-{fixture_id}",
                phone_number="+38763000001", credential_ref="test-secret",
                channel_type="dedicated", status="active",
            )
            channels.link_salon(tenant_id=tenant.id, salon_id=salon.id,
                                channel_id=channel.id)
            self.tenant_id = tenant.id
            self.salon_id = salon.id
            self.employee_id = employee.id
            self.service_id = service.id
            self.channel = ChannelConfig(
                id=channel.id, provider=channel.provider,
                provider_channel_id=channel.provider_channel_id,
                credential_ref=channel.credential_ref, status=channel.status,
            )
        # Register cleanup only after the fixture transaction committed.
        self.addCleanup(self.cleanup_fixture)
        self.processor = WebhookProcessor(
            session_factory=self.factory,
            message_handler=ConversationMessageHandler(clock=lambda: self.now),
            clock=lambda: self.now,
        )
    def cleanup_fixture(self):
        from sqlalchemy import delete, text
        from core.database import Base
        from models.working_hours import WorkingHours
        from models.employee_service import EmployeeService

        # Only this test's UUIDs are removed. Do not truncate tables or remove
        # sandbox data. Explicit dependency order also works with RESTRICT FKs.
        channel_id = self.channel.id
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text("SELECT current_database()")),
                             "reservix_dev")
            scopes = [
                ("outbound_messages", "channel_id", channel_id),
                ("processed_webhook_messages", "channel_id", channel_id),
                ("conversation_sessions", "channel_id", channel_id),
                ("customer_salon_preferences", "channel_id", channel_id),
                ("appointments", "salon_id", self.salon_id),
                ("customer_identities", "tenant_id", self.tenant_id),
                ("customers", "tenant_id", self.tenant_id),
                (EmployeeService.__tablename__, "employee_id", self.employee_id),
                (WorkingHours.__tablename__, "employee_id", self.employee_id),
                ("salon_channels", "channel_id", channel_id),
                ("services", "id", self.service_id),
                ("employees", "id", self.employee_id),
                ("salons", "id", self.salon_id),
                ("whatsapp_channels", "id", channel_id),
                ("tenants", "id", self.tenant_id),
            ]
            for table_name, column, value in scopes:
                table = Base.metadata.tables[table_name]
                session.execute(delete(table).where(table.c[column] == value))

    def parallel(self, jobs, operation):
        """Start operations together; return results and propagate all failures."""
        barrier = Barrier(len(jobs), timeout=20)

        def run(job):
            barrier.wait()
            return operation(job)

        with ThreadPoolExecutor(max_workers=len(jobs)) as executor:
            futures = [executor.submit(run, job) for job in jobs]
            return [future.result(timeout=60) for future in futures]

    def message(self, sender=None, *, text=None, option_id=None):
        from integrations.whatsapp.v2.contracts import IncomingMessage, WhatsAppRecipient
        return IncomingMessage(
            channel_id=self.channel.id, provider_message_id=str(uuid4()),
            sender=WhatsAppRecipient("phone", sender or self.sender),
            timestamp=self.now,
            message_type="button_reply" if option_id is not None else "text",
            text=text, selected_option_id=option_id,
        )

    def process(self, message):
        return self.processor.process_message(channel=self.channel, message=message)

    def outbox(self, message):
        from repositories.postgres.outbox_repository import OutboxRepository
        with self.factory() as session:
            row = OutboxRepository(session).get_by_source(
                self.channel.id, message.provider_message_id,
            )
            self.assertIsNotNone(row)
            return row

    def send(self, message):
        self.assertTrue(self.process(message))
        return self.outbox(message)

    def option(self, row, title):
        options = row.payload["options"]
        match = next((o for o in options if o["title"] == title), None)
        self.assertIsNotNone(match, f"Missing {title!r}; options: {options}")
        return match["id"]

    def prepare_booking(self, sender):
        row = self.send(self.message(sender, text="Želim termin"))
        for title in ("Šišanje", "Marko"):
            row = self.send(self.message(sender, option_id=self.option(row, title)))
        self.assertEqual(row.payload["options"], [])
        self.assertIn("09:00", row.payload["text"])
        row = self.send(self.message(sender, text="danas u 09:00"))
        row = self.send(self.message(sender, text="Test Klijent"))
        return self.message(sender, option_id=self.option(row, "Potvrdi rezervaciju"))

    def count(self, model, *conditions):
        from sqlalchemy import func, select
        with self.factory() as session:
            return session.scalar(select(func.count()).select_from(model).where(*conditions))

    def appointments(self):
        from sqlalchemy import select
        from models import Appointment
        with self.factory() as session:
            return list(session.scalars(select(Appointment).where(
                Appointment.salon_id == self.salon_id,
            )).all())

    def assert_customer_count(self, expected):
        from models import Customer, CustomerIdentity
        self.assertEqual(self.count(Customer, Customer.tenant_id == self.tenant_id), expected)
        self.assertEqual(self.count(CustomerIdentity,
                                    CustomerIdentity.tenant_id == self.tenant_id), expected)

    def assert_source_count(self, message, expected=1):
        from models import ProcessedWebhookMessage, OutboundMessage
        self.assertEqual(self.count(ProcessedWebhookMessage,
                                    ProcessedWebhookMessage.channel_id == self.channel.id,
                                    ProcessedWebhookMessage.provider_message_id == message.provider_message_id),
                         expected)
        self.assertEqual(self.count(OutboundMessage,
                                    OutboundMessage.channel_id == self.channel.id,
                                    OutboundMessage.inbound_message_id == message.provider_message_id),
                         expected)

    def test_eight_customers_compete_for_one_slot(self):
        senders = [f"+3876391000{i:02d}" for i in range(8)]
        # All customers see the exact same offer before any of them confirms.
        confirmations = [self.prepare_booking(sender) for sender in senders]
        self.assertEqual(self.appointments(), [])
        self.assert_customer_count(0)
        results = self.parallel(confirmations, self.process)
        self.assertEqual(results, [True] * 8)
        appointments = self.appointments()
        self.assertEqual(len(appointments), 1)
        self.assertEqual(appointments[0].status, "confirmed")
        self.assertEqual(appointments[0].starts_at.astimezone(self.now.tzinfo).hour, 9)
        self.assert_customer_count(1)
        replies = [self.outbox(message).payload["text"] for message in confirmations]
        self.assertEqual(sum("Vaša rezervacija je potvrđena" in reply for reply in replies), 1)
        self.assertEqual(sum("se promijenila" in reply for reply in replies), 7)
        for message in confirmations:
            self.assert_source_count(message)

    def test_same_webhook_eight_times(self):
        from models import OutboundMessage, ConversationSession
        message = self.message(text="Pozdrav")
        results = self.parallel([message] * 8, self.process)
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 7)
        self.assert_source_count(message)
        self.assertEqual(self.count(OutboundMessage,
                                    OutboundMessage.channel_id == self.channel.id), 1)
        self.assertEqual(self.count(ConversationSession,
                                    ConversationSession.channel_id == self.channel.id), 1)

    def test_same_confirmation_webhook_eight_times(self):
        from models import OutboundMessage
        confirmation = self.prepare_booking(self.sender)
        before = self.count(OutboundMessage, OutboundMessage.channel_id == self.channel.id)
        results = self.parallel([confirmation] * 8, self.process)
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 7)
        self.assertEqual(len(self.appointments()), 1)
        self.assert_customer_count(1)
        self.assert_source_count(confirmation)
        self.assertEqual(self.count(OutboundMessage,
                                    OutboundMessage.channel_id == self.channel.id), before + 1)

    def test_same_button_different_webhook_ids(self):
        confirmation = self.prepare_booking(self.sender)
        messages = [replace(confirmation, provider_message_id=str(uuid4())) for _ in range(4)]
        results = self.parallel(messages, self.process)
        self.assertEqual(results, [True] * 4)
        self.assertEqual(len(self.appointments()), 1)
        self.assert_customer_count(1)
        replies = [self.outbox(message).payload["text"] for message in messages]
        self.assertEqual(sum("Vaša rezervacija je potvrđena" in reply for reply in replies), 1)
        for message in messages:
            self.assert_source_count(message)

    def test_same_customer_four_nonoverlapping_bookings(self):
        from sqlalchemy import text
        from services.postgres import CustomerService
        scope = dict(tenant_id=self.tenant_id, salon_id=self.salon_id,
                     channel_id=self.channel.id, sender_type="phone", sender=self.sender)
        with self.factory() as session:
            service = CustomerService(session, clock=lambda: self.now)
            slots = service.booking_service.availability_service.get_available_slots(
                tenant_id=self.tenant_id, salon_id=self.salon_id,
                service_id=self.service_id, employee_id=self.employee_id,
                start_date=self.now.date(), now=self.now,
            )
            slots = [slot for slot in slots if slot.local_start.minute == 0][:4]
        self.assertEqual(len(slots), 4)
        self.assert_customer_count(0)
        # In this case, all four transactions acquire distinct physical DB
        # connections BEFORE competing for the customer identity lock.
        db_barrier = Barrier(4, timeout=20)

        def book(slot):
            with self.factory.begin() as session:
                pid = session.scalar(text("SELECT pg_backend_pid()"))
                db_barrier.wait()
                result = CustomerService(session, clock=lambda: self.now).book_for_sender(
                    **scope, expected_slot=slot, full_name="Test Klijent",
                )
                return pid, result.id, result.customer_id

        results = self.parallel(slots, book)
        self.assertEqual(len({r[0] for r in results}), 4)
        self.assertEqual(len({r[1] for r in results}), 4)
        self.assertEqual(len({r[2] for r in results}), 1)
        self.assertEqual(len(self.appointments()), 4)
        self.assertTrue(all(a.status == "confirmed" for a in self.appointments()))
        self.assert_customer_count(1)

    def test_concurrent_messages_keep_one_session_and_current_menu(self):
        from sqlalchemy import select
        from models import ConversationSession, OutboundMessage
        messages = [self.message(text="Izbornik") for _ in range(4)]
        results = self.parallel(messages, self.process)
        self.assertEqual(results, [True] * 4)
        with self.factory() as session:
            conversations = session.scalars(select(ConversationSession).where(
                ConversationSession.channel_id == self.channel.id,
            )).all()
            rows = session.scalars(select(OutboundMessage).where(
                OutboundMessage.channel_id == self.channel.id,
            ).order_by(OutboundMessage.id)).all()
            self.assertEqual(len(conversations), 1)
            self.assertEqual(len(rows), 4)
            current = conversations[0]
            self.assertEqual(current.state, "main_menu")
            self.assertEqual(current.salon_id, self.salon_id)
            self.assertEqual([o["id"] for o in current.context["menu"]["options"]],
                             [o["id"] for o in rows[-1].payload["options"]])
            ids = [o["id"] for row in rows for o in row.payload["options"]]
            self.assertEqual(len(ids), 12)
            self.assertEqual(len(set(ids)), 12)
        for message in messages:
            self.assert_source_count(message)
        self.assertEqual(self.appointments(), [])
        self.assert_customer_count(0)


if __name__ == "__main__":
    unittest.main()
