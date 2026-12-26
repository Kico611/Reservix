"""Schema tests only: no provider requests, no committed test data."""
import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestOutboxExpirationSchema(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from repositories.postgres import ChannelRepository
        from repositories.postgres.outbox_repository import OutboxRepository
        self.assertIn(engine.url.host, {"localhost", "127.0.0.1", "::1"})
        self.s = SessionLocal()
        self.addCleanup(self.s.close)
        self.addCleanup(self.s.rollback)
        self.assertEqual(self.s.scalar(text("SELECT current_database()")), "reservix_dev")
        self.channel_id = ChannelRepository(self.s).create(
            name="Expiry test", provider="whapi", provider_channel_id=str(uuid4()),
            phone_number="+38763000001", credential_ref="test", channel_type="shared", status="active").id
        self.repo = OutboxRepository(self.s)

    def enqueue(self):
        return self.repo.enqueue(channel_id=self.channel_id, inbound_message_id=str(uuid4()),
                                 recipient_type="phone", recipient_value="+38763001234", text="Test")

    def test_existing_enqueue_remains_compatible(self):
        row = self.enqueue()
        self.s.refresh(row)
        self.assertIsNotNone(row.expires_at)
        self.assertEqual(row.status, "pending")

    def test_timezone_aware_expiry_roundtrip(self):
        row = self.enqueue()
        deadline = datetime.now(timezone.utc) + timedelta(minutes=5)
        row.expires_at = deadline
        self.s.flush()
        self.s.refresh(row)
        self.assertEqual(row.expires_at, deadline)
        self.assertIsNotNone(row.expires_at.utcoffset())

    def test_expired_is_valid_terminal_status(self):
        row = self.enqueue()
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        row.status = "expired"
        row.last_error_code = "message_expired"
        self.s.flush()
        self.s.refresh(row)
        self.assertEqual(row.status, "expired")
        self.assertEqual(row.attempts, 0)
        self.assertIsNone(row.claim_token)
        self.assertIsNone(row.sent_at)

    def test_invalid_status_still_rejected(self):
        from sqlalchemy.exc import IntegrityError
        row = self.enqueue()
        with self.assertRaises(IntegrityError):
            with self.s.begin_nested():
                row.status = "not_a_status"
                self.s.flush()

    def test_expiry_index_exists(self):
        from sqlalchemy import text
        definition = self.s.scalar(text("SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema() AND tablename = 'outbound_messages' AND indexname = 'ix_outbound_messages_pending_expiry'"))
        self.assertIsNotNone(definition)
        self.assertIn("expires_at", definition)
        self.assertIn("pending", definition)
