import os
import unittest
from datetime import datetime, time
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled",
)
class TestPostgresOutbox(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from repositories.postgres import (
            TenantRepository, SalonRepository, ChannelRepository,
            EmployeeRepository, ServiceRepository, ScheduleRepository,
        )
        from integrations.whatsapp.v2.contracts import ChannelConfig
        from services.postgres.messaging.conversation_message_handler import ConversationMessageHandler
        from services.postgres.messaging.webhook_processor import WebhookProcessor

        # A single connection with an outer rollback-only transaction.
        # WebhookProcessor uses its usual session_factory.begin() API;
        # each such transaction is isolated by a PostgreSQL SAVEPOINT.
        connection = engine.connect()
        self.addCleanup(connection.close)
        transaction = connection.begin()
        self.addCleanup(transaction.rollback)
        self.assertEqual(
            connection.execute(text("SELECT current_database()")).scalar_one(),
            "reservix_dev",
        )
        self.factory = sessionmaker(
            bind=connection, autoflush=False, expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        self.now = datetime(2027, 1, 18, 8, 45, tzinfo=ZoneInfo("Europe/Sarajevo"))
        self.sender = "+38763123456"
        self.handler = ConversationMessageHandler(clock=lambda: self.now)
        self.processor = WebhookProcessor(
            session_factory=self.factory, message_handler=self.handler, clock=lambda: self.now,
        )

        with self.factory.begin() as session:
            tenant = TenantRepository(session).create(name="Outbox Test Tenant")
            salon = SalonRepository(session).create(
                tenant_id=tenant.id, name="Outbox Salon", city="Mostar",
                country="BA", currency="BAM", timezone="Europe/Sarajevo",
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
                tenant_id=tenant.id, salon_id=salon.id, employee_id=employee.id,
                service_id=service.id,
            )
            ScheduleRepository(session).replace_working_hours(
                tenant_id=tenant.id, salon_id=salon.id, employee_id=employee.id,
                day_of_week=0, intervals=[(time(9), time(16))],
            )
            channels = ChannelRepository(session)
            channel = channels.create(
                name="Outbox Dedicated Channel", provider="whapi",
                provider_channel_id=f"outbox-test-{uuid4()}",
                phone_number="+38763000001", credential_ref="test-secret",
                channel_type="dedicated", status="active",
            )
            channels.link_salon(
                tenant_id=tenant.id, salon_id=salon.id, channel_id=channel.id,
            )
            self.tenant_id = tenant.id
            self.salon_id = salon.id
            self.channel = ChannelConfig(
                id=channel.id, provider=channel.provider,
                provider_channel_id=channel.provider_channel_id,
                credential_ref=channel.credential_ref, status=channel.status,
            )

    def message(self, text=None, option_id=None):
        from integrations.whatsapp.v2.contracts import IncomingMessage, WhatsAppRecipient
        return IncomingMessage(
            channel_id=self.channel.id, provider_message_id=str(uuid4()),
            sender=WhatsAppRecipient("phone", self.sender),
            timestamp=self.now,
            message_type="button_reply" if option_id is not None else "text",
            text=text, selected_option_id=option_id,
        )

    def process(self, message, processor=None):
        return (processor or self.processor).process_message(
            channel=self.channel, message=message,
        )

    def outbox_record(self, message):
        from repositories.postgres.outbox_repository import OutboxRepository
        with self.factory() as session:
            return OutboxRepository(session).get_by_source(
                self.channel.id, message.provider_message_id,
            )

    def processed(self, message):
        from repositories.postgres import ProcessedMessageRepository
        with self.factory() as session:
            return ProcessedMessageRepository(session).is_processed(
                self.channel.id, message.provider_message_id,
            )

    def active_session(self):
        from repositories.postgres import SessionRepository
        with self.factory() as session:
            return SessionRepository(session).get_active(
                channel_id=self.channel.id, sender_type="phone", sender=self.sender,
            )

    def counts(self):
        from sqlalchemy import func, select
        from models import Appointment, Customer
        with self.factory() as session:
            appointments = session.scalar(
                select(func.count()).select_from(Appointment)
                .where(Appointment.salon_id == self.salon_id)
            )
            customers = session.scalar(
                select(func.count()).select_from(Customer)
                .where(Customer.tenant_id == self.tenant_id)
            )
            return appointments, customers

    def send(self, text):
        message = self.message(text=text)
        self.assertTrue(self.process(message))
        return self.outbox_record(message)

    def choose(self, record, title):
        options = record.payload["options"]
        option = next((o for o in options if o["title"] == title), None)
        self.assertIsNotNone(option, f"Missing {title!r}; available: {options}")
        message = self.message(option_id=option["id"])
        self.assertTrue(self.process(message))
        return self.outbox_record(message)

    def test_webhook_stores_response_and_deduplicates(self):
        from sqlalchemy import func, select
        from models.outbound_message import OutboundMessage
        message = self.message(text="Pozdrav")
        self.assertTrue(self.process(message))
        first = self.outbox_record(message)
        self.assertIsNotNone(first)
        self.assertEqual(first.status, "pending")
        self.assertEqual(first.attempts, 0)
        self.assertEqual(first.recipient_type, "phone")
        self.assertEqual(first.recipient_value, self.sender)
        self.assertEqual(first.payload["version"], 1)
        self.assertIn("Outbox Salon", first.payload["text"])
        self.assertEqual(len(first.payload["options"]), 3)
        self.assertTrue(first.payload["allow_numeric_selection"])
        self.assertTrue(self.processed(message))
        self.assertFalse(self.process(message))
        with self.factory() as session:
            count = session.scalar(
                select(func.count()).select_from(OutboundMessage)
                .where(OutboundMessage.channel_id == self.channel.id)
            )
        self.assertEqual(count, 1)
        self.assertEqual(self.outbox_record(message).id, first.id)

    def test_outbox_preserves_current_menu_and_enqueue_order(self):
        first = self.send("Pozdrav")
        second = self.send("Izbornik")
        self.assertLess(first.id, second.id)
        current_options = self.active_session().context["menu"]["options"]
        self.assertEqual(
            [option["id"] for option in second.payload["options"]],
            [option["id"] for option in current_options],
        )
        self.assertTrue(
            set(option["id"] for option in first.payload["options"]).isdisjoint(
                option["id"] for option in second.payload["options"]
            )
        )
        for option in second.payload["options"]:
            self.assertEqual(set(option), {"id", "title", "description"})

    def test_booking_and_outbox_rollback_together_and_retry(self):
        from services.postgres.messaging.webhook_processor import WebhookProcessor
        record = self.send("Želim termin")
        record = self.choose(record, "Šišanje")
        record = self.choose(record, "Marko")
        self.assertEqual(record.payload["options"], [])
        self.assertIn("09:00", record.payload["text"])
        record = self.send("danas u 09:00")
        self.assertEqual(self.active_session().state, "enter_customer_name")
        record = self.send("Ivan Marić")
        self.assertEqual(self.active_session().state, "confirm_booking")
        self.assertFalse(record.payload["allow_numeric_selection"])
        self.assertEqual(self.counts(), (0, 0))
        confirmation = next(
            option["id"] for option in record.payload["options"]
            if option["title"] == "Potvrdi rezervaciju"
        )
        message = self.message(option_id=confirmation)

        def fail_after_enqueue(session, channel, incoming):
            self.handler(session, channel, incoming)
            raise RuntimeError("Injected failure before commit")

        failing_processor = WebhookProcessor(
            session_factory=self.factory, message_handler=fail_after_enqueue, clock=lambda: self.now,
        )
        with self.assertRaisesRegex(RuntimeError, "Injected failure"):
            self.process(message, processor=failing_processor)

        self.assertEqual(self.counts(), (0, 0))
        self.assertFalse(self.processed(message))
        self.assertIsNone(self.outbox_record(message))
        self.assertEqual(self.active_session().state, "confirm_booking")

        # The same provider message can safely be retried after rollback.
        self.assertTrue(self.process(message))
        self.assertEqual(self.counts(), (1, 1))
        self.assertTrue(self.processed(message))
        saved = self.outbox_record(message)
        self.assertEqual(saved.status, "pending")
        self.assertIn("Vaša rezervacija je potvrđena", saved.payload["text"])
        self.assertEqual(self.active_session().state, "main_menu")
        self.assertFalse(self.process(message))
        self.assertEqual(self.counts(), (1, 1))
        self.assertEqual(self.outbox_record(message).id, saved.id)

    def test_database_rejects_duplicate_outbox_source(self):
        from sqlalchemy.exc import IntegrityError
        from repositories.postgres.outbox_repository import OutboxRepository
        source = str(uuid4())
        values = dict(
            channel_id=self.channel.id, inbound_message_id=source,
            recipient_type="phone", recipient_value=self.sender,
            text="Test message",
        )
        with self.factory.begin() as session:
            repo = OutboxRepository(session)
            original = repo.enqueue(**values)
            with self.assertRaises(IntegrityError):
                with session.begin_nested():
                    repo.enqueue(**values)
            self.assertEqual(repo.get_by_source(self.channel.id, source).id, original.id)


if __name__ == "__main__":
    unittest.main()
