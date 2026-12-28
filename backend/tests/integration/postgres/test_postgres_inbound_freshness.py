import os
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestInboundFreshness(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from models.whatsapp_channel import WhatsAppChannel
        from services.postgres.messaging.webhook_processor import WebhookProcessor
        self.assertIn(engine.url.host, {"localhost", "127.0.0.1", "::1"})
        self.factory = SessionLocal
        self.now = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
        self.channel_ids = [uuid4(), uuid4()]
        with self.factory.begin() as s:
            self.assertEqual(s.scalar(text("SELECT current_database()")), "reservix_dev")
            for cid in self.channel_ids:
                s.add(WhatsAppChannel(id=cid, name="Inbound freshness test", provider="whapi",
                    provider_channel_id=str(uuid4()), phone_number="+38763000001", credential_ref="test",
                    channel_type="shared", status="active"))
        self.addCleanup(self.cleanup)
        self.handler = Mock()
        self.processor = WebhookProcessor(session_factory=self.factory, message_handler=self.handler,
                                          clock=lambda: self.now)
        self.channel = self.processor.get_channel(self.channel_ids[0])

    def cleanup(self):
        from sqlalchemy import delete
        from models import ProcessedWebhookMessage, WhatsAppChannel
        with self.factory.begin() as s:
            s.execute(delete(ProcessedWebhookMessage).where(ProcessedWebhookMessage.channel_id.in_(self.channel_ids)))
            s.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id.in_(self.channel_ids)))

    def message(self, seconds=0, sender="+38763123456", channel=None):
        from integrations.whatsapp.v2.contracts import IncomingMessage, WhatsAppRecipient
        return IncomingMessage(channel_id=(channel or self.channel).id, provider_message_id=str(uuid4()),
            sender=WhatsAppRecipient("phone", sender), timestamp=self.now + timedelta(seconds=seconds),
            message_type="text", text="POTVRDI ABC12345")

    def batch(self, *messages, channel=None):
        return self.processor.process_batch(channel=channel or self.channel, messages=messages)

    def disposition(self, message):
        from models.processed_webhook_message import ProcessedWebhookMessage
        with self.factory() as s:
            row = s.get(ProcessedWebhookMessage, (message.channel_id, message.provider_message_id))
            return row.disposition if row else None

    def test_stale_acknowledged_once_without_handler(self):
        old = self.message(-300)
        result = self.batch(old, old)
        self.assertEqual((result.processed, result.duplicates, result.ignored), (0, 1, 1))
        self.assertEqual(self.disposition(old), "stale")
        self.handler.assert_not_called()

    def test_future_does_not_poison_watermark(self):
        future, current = self.message(31), self.message()
        result = self.batch(future, current)
        self.assertEqual((result.processed, result.ignored), (1, 1))
        self.assertEqual(self.disposition(future), "future_timestamp")
        self.handler.assert_called_once()

    def test_order_persists_across_processor_instances(self):
        from services.postgres.messaging.webhook_processor import WebhookProcessor
        recent, old = self.message(-5), self.message(-10)
        self.assertTrue(self.processor.process_message(channel=self.channel, message=recent))
        self.processor = WebhookProcessor(session_factory=self.factory, message_handler=self.handler, clock=lambda: self.now)
        self.assertEqual(self.batch(old).ignored, 1)
        self.assertEqual(self.disposition(old), "out_of_order")
        self.handler.assert_called_once()

    def test_equal_second_distinct_ids_and_sender_scope(self):
        result = self.batch(self.message(), self.message(), self.message(-20, sender="+38763123457"))
        self.assertEqual((result.processed, result.ignored), (3, 0))

    def test_channel_scope(self):
        other = self.processor.get_channel(self.channel_ids[1])
        self.assertEqual(self.batch(self.message()).processed, 1)
        self.assertEqual(self.batch(self.message(-20, channel=other), channel=other).processed, 1)

    def test_handler_failure_rolls_back_dedup_and_watermark(self):
        newest = self.message()
        self.handler.side_effect = RuntimeError("simulated rollback")
        with self.assertRaises(RuntimeError):
            self.batch(newest)
        self.assertIsNone(self.disposition(newest))
        self.handler.side_effect = None
        self.assertEqual(self.batch(self.message(-10), newest).processed, 2)

    def test_naive_timestamp_ignored(self):
        bad = replace(self.message(), timestamp=self.now.replace(tzinfo=None))
        self.assertEqual(self.batch(bad).ignored, 1)
        self.assertEqual(self.disposition(bad), "invalid_timestamp")
        self.handler.assert_not_called()
