import os
import unittest

from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestWebhookProcessorIntegration(unittest.TestCase):

    def setUp(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            ChannelRepository,
        )

        from services.postgres.messaging.webhook_processor import (
            WebhookProcessor,
        )

        self.session_factory = SessionLocal

        self.handled_messages = []
        self.failed_message_id = None

        with SessionLocal.begin() as session:

            self.assertEqual(
                session.execute(
                    text("SELECT current_database()")
                ).scalar_one(),
                "reservix_dev"
            )

            channel_repo = ChannelRepository(session)

            channel = channel_repo.create(
                name="Webhook Processor Test",
                provider="whapi",
                provider_channel_id=(
                    f"webhook-test-{uuid4()}"
                ),
                phone_number="+38763000001",
                credential_ref="test-secret",
                channel_type="shared",
                status="active"
            )

            self.channel_id = channel.id

        self.addCleanup(
            self.cleanup_database
        )

        self.processor = WebhookProcessor(
            session_factory=SessionLocal,
            message_handler=self.handle_message
        )

        self.channel = self.processor.get_channel(
            self.channel_id
        )

    def cleanup_database(self):

        from sqlalchemy import delete, text

        from models import (
            ProcessedWebhookMessage,
            WhatsAppChannel,
        )

        with self.session_factory.begin() as session:

            self.assertEqual(
                session.execute(
                    text("SELECT current_database()")
                ).scalar_one(),
                "reservix_dev"
            )

            session.execute(
                delete(ProcessedWebhookMessage)
                .where(
                    ProcessedWebhookMessage.channel_id
                    == self.channel_id
                )
            )

            session.execute(
                delete(WhatsAppChannel)
                .where(
                    WhatsAppChannel.id
                    == self.channel_id
                )
            )

    def handle_message(
        self,
        session,
        channel,
        message
    ):

        from repositories.postgres import (
            ProcessedMessageRepository,
        )

        repository = ProcessedMessageRepository(
            session
        )

        # Evidencija poruke mora postojati
        # unutar iste transakcije.
        self.assertTrue(
            repository.is_processed(
                channel.id,
                message.provider_message_id
            )
        )

        if (
            message.provider_message_id
            == self.failed_message_id
        ):

            raise RuntimeError(
                "Simulated message processing failure"
            )

        self.handled_messages.append(
            message.provider_message_id
        )

    def message(self, message_id):

        from integrations.whatsapp.v2 import (
            IncomingMessage,
            WhatsAppRecipient,
        )

        return IncomingMessage(
            channel_id=self.channel_id,
            provider_message_id=message_id,
            sender=WhatsAppRecipient(
                "phone",
                "+38763123456"
            ),
            message_type="text",
            timestamp=datetime.now(timezone.utc),
            text="Testna poruka"
        )

    def is_processed(self, message_id):

        from repositories.postgres import (
            ProcessedMessageRepository,
        )

        with self.session_factory() as session:

            repository = ProcessedMessageRepository(
                session
            )

            return repository.is_processed(
                self.channel_id,
                message_id
            )

    def test_message_processed_only_once(self):

        message = self.message("message-001")

        first = self.processor.process_message(
            channel=self.channel,
            message=message
        )

        second = self.processor.process_message(
            channel=self.channel,
            message=message
        )

        self.assertTrue(first)
        self.assertFalse(second)

        self.assertEqual(
            self.handled_messages,
            ["message-001"]
        )

        self.assertTrue(
            self.is_processed("message-001")
        )

    def test_failed_batch_can_be_retried(self):

        messages = (
            self.message("message-001"),
            self.message("message-002"),
            self.message("message-003")
        )

        self.failed_message_id = "message-002"

        with self.assertRaises(RuntimeError):

            self.processor.process_batch(
                channel=self.channel,
                messages=messages
            )

        # Prva poruka je spremljena.
        self.assertTrue(
            self.is_processed("message-001")
        )

        # Druga je ponistena rollbackom.
        self.assertFalse(
            self.is_processed("message-002")
        )

        # Treca nije obradjena.
        self.assertFalse(
            self.is_processed("message-003")
        )

        self.failed_message_id = None

        result = self.processor.process_batch(
            channel=self.channel,
            messages=messages
        )

        self.assertEqual(
            result.processed,
            2
        )

        self.assertEqual(
            result.duplicates,
            1
        )

        self.assertEqual(
            self.handled_messages,
            [
                "message-001",
                "message-002",
                "message-003"
            ]
        )

        self.assertTrue(
            self.is_processed("message-002")
        )

        self.assertTrue(
            self.is_processed("message-003")
        )

    def test_message_channel_mismatch(self):

        message = replace(
            self.message("message-001"),
            channel_id=uuid4()
        )

        with self.assertRaises(ValueError):

            self.processor.process_message(
                channel=self.channel,
                message=message
            )

        self.assertEqual(
            self.handled_messages,
            []
        )

        self.assertFalse(
            self.is_processed("message-001")
        )

    def test_channel_deactivated_before_processing(self):

        from repositories.postgres import (
            ChannelRepository,
        )

        from integrations.whatsapp.v2.exceptions import (
            ChannelUnavailableError,
        )

        with self.session_factory.begin() as session:

            repository = ChannelRepository(session)

            repository.set_status(
                self.channel_id,
                "inactive"
            )

        with self.assertRaises(
            ChannelUnavailableError
        ):

            self.processor.process_message(
                channel=self.channel,
                message=self.message("message-001")
            )

        self.assertFalse(
            self.is_processed("message-001")
        )


if __name__ == "__main__":
    unittest.main()