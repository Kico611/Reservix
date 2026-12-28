import os
import unittest
from unittest.mock import Mock
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL integration tests are disabled")
class TestPostgresDeliveryWebhook(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        from repositories.postgres import ChannelRepository
        from services.postgres.messaging.webhook_processor import WebhookProcessor
        self.factory = SessionLocal
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text("SELECT current_database()")), "reservix_dev")
            row = ChannelRepository(session).create(name="Receipt test", provider="whapi",
                provider_channel_id=f"receipt-test-{uuid4()}", phone_number="+38763000001",
                credential_ref="test-secret", channel_type="shared", status="active")
            self.channel_id = row.id
        self.addCleanup(self.cleanup_channel)
        self.handler = Mock()
        self.processor = WebhookProcessor(session_factory=self.factory, message_handler=self.handler)
        self.channel = self.processor.get_channel(self.channel_id)

    def cleanup_channel(self):
        from sqlalchemy import delete
        from models import WhatsAppChannel
        from models.delivery_receipt import DeliveryReceipt
        with self.factory.begin() as session:
            session.execute(delete(DeliveryReceipt).where(DeliveryReceipt.channel_id == self.channel_id))
            session.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id == self.channel_id))

    def test_status_commit_duplicates_and_order(self):
        from integrations.whatsapp.v2.whapi_status_parser import parse_status_receipts
        from repositories.postgres.delivery_receipt_repository import DeliveryReceiptRepository
        receipts, _ = parse_status_receipts([{"id": "m", "status": "read"},
            {"id": "m", "status": "sent"}, {"id": "m", "status": "read"}])
        result = self.processor.process_status_batch(channel=self.channel, receipts=receipts)
        self.assertEqual((result.processed, result.duplicates), (2, 1))
        result = self.processor.process_status_batch(channel=self.channel, receipts=receipts)
        self.assertEqual((result.processed, result.duplicates), (0, 3))
        with self.factory() as session:
            self.assertEqual(DeliveryReceiptRepository(session).get_status(
                channel_id=self.channel_id, provider_message_id="m"), "read")
        self.handler.assert_not_called()
