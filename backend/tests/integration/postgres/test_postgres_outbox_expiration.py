"""No real HTTP calls. All committed fixtures are removed in cleanup."""
import os
import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestOutboxExpiration(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from repositories.postgres import ChannelRepository
        from integrations.whatsapp.v2.gateway import WhatsAppGateway
        from services.postgres.runtime.outbox_worker import OutboxWorker
        self.assertIn(engine.url.host, {"localhost", "127.0.0.1", "::1"})
        self.factory = SessionLocal
        with self.factory.begin() as s:
            self.assertEqual(s.scalar(text("SELECT current_database()")), "reservix_dev")
            self.channel_id = ChannelRepository(s).create(name="Expiry tests", provider="whapi",
                provider_channel_id=str(uuid4()), phone_number="+38763000001",
                credential_ref="test", channel_type="shared", status="active").id
        self.addCleanup(self.cleanup_channel)
        self.gateway = AsyncMock(spec=WhatsAppGateway)
        self.worker = OutboxWorker(session_factory=self.factory, gateway=self.gateway, channel_id=self.channel_id)

    def cleanup_channel(self):
        from sqlalchemy import delete
        from models import WhatsAppChannel, OutboundMessage
        from models.delivery_receipt import DeliveryReceipt
        with self.factory.begin() as s:
            s.execute(delete(DeliveryReceipt).where(DeliveryReceipt.channel_id == self.channel_id))
            s.execute(delete(OutboundMessage).where(OutboundMessage.channel_id == self.channel_id))
            s.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id == self.channel_id))

    def enqueue(self, **kwargs):
        from repositories.postgres.outbox_repository import OutboxRepository
        with self.factory.begin() as s:
            return OutboxRepository(s).enqueue(channel_id=self.channel_id, inbound_message_id=str(uuid4()),
                recipient_type="phone", recipient_value="+38763001234", text="Test", **kwargs).id

    def row(self, id):
        from models import OutboundMessage
        with self.factory() as s:
            return s.get(OutboundMessage, id)

    def age(self, id, *, legacy=False):
        from sqlalchemy import func, update
        from models import OutboundMessage
        values = {"expires_at": None, "created_at": func.clock_timestamp() - timedelta(minutes=20)} if legacy else {
            "expires_at": func.clock_timestamp() - timedelta(seconds=1)}
        with self.factory.begin() as s:
            s.execute(update(OutboundMessage).where(OutboundMessage.id == id).values(**values))

    def claim(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        with self.factory.begin() as s:
            return OutboxDispatchRepository(s).claim_next(channel_id=self.channel_id)

    def test_deadlines_persisted(self):
        plain = self.row(self.enqueue())
        menu = self.row(self.enqueue(options=[{"id": "a", "title": "A"}]))
        self.assertGreater((plain.expires_at - plain.created_at).total_seconds(), 590)
        self.assertLessEqual((plain.expires_at - plain.created_at).total_seconds(), 600)
        self.assertGreater((menu.expires_at - menu.created_at).total_seconds(), 290)
        self.assertLessEqual((menu.expires_at - menu.created_at).total_seconds(), 300)

    def test_short_lived_text_has_menu_ttl(self):
        row = self.row(self.enqueue(short_lived=True))
        self.assertGreater((row.expires_at - row.created_at).total_seconds(), 290)
        self.assertLessEqual((row.expires_at - row.created_at).total_seconds(), 300)

    async def test_expiry_during_channel_outage_and_fresh_fifo(self):
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        from integrations.whatsapp.v2.contracts import SendResult
        old = self.enqueue()
        fresh = self.enqueue()
        self.age(old)
        with self.factory.begin() as s:
            self.assertTrue(ChannelCircuitRepository(s).record_error(self.channel_id, "http_401"))
        self.assertFalse(await self.worker.run_once())
        self.assertEqual(self.row(old).status, "expired")
        self.assertEqual(self.row(old).attempts, 0)
        self.assertEqual(self.row(fresh).status, "pending")
        self.gateway.send_text.assert_not_awaited()
        with self.factory.begin() as s:
            self.assertTrue(ChannelCircuitRepository(s).clear(self.channel_id))
        self.gateway.send_text.return_value = SendResult(self.channel_id, "expiry-test", "sent")
        self.assertTrue(await self.worker.run_once())
        self.assertEqual(self.row(fresh).status, "sent")
        self.gateway.send_text.assert_awaited_once()

    async def test_legacy_pending_cannot_send(self):
        old = self.enqueue()
        self.age(old, legacy=True)
        self.assertFalse(await self.worker.run_once())
        self.assertEqual(self.row(old).status, "expired")
        self.gateway.send_text.assert_not_awaited()

    async def test_claim_expires_before_http(self):
        row_id = self.enqueue()
        original = self.worker._claim
        def delayed_claim():
            claim = original()
            self.age(row_id)
            return claim
        with patch.object(self.worker, "_claim", side_effect=delayed_claim):
            self.assertTrue(await self.worker.run_once())
        row = self.row(row_id)
        self.assertEqual(row.status, "expired")
        self.assertIsNone(row.claim_token)
        self.assertIsNone(row.sent_at)
        self.gateway.send_text.assert_not_awaited()

    async def test_unknown_remains_unknown(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        row_id = self.enqueue()
        claim = self.claim()
        with self.factory.begin() as s:
            self.assertTrue(OutboxDispatchRepository(s).mark_unknown(claim, "delivery_unknown"))
        self.age(row_id)
        self.assertFalse(await self.worker.run_once())
        self.assertEqual(self.row(row_id).status, "unknown")
        self.gateway.send_text.assert_not_awaited()

    async def test_expired_lease_remains_unknown_not_expired(self):
        from sqlalchemy import func, update
        from models import OutboundMessage
        row_id = self.enqueue()
        self.claim()
        self.age(row_id)
        with self.factory.begin() as s:
            s.execute(update(OutboundMessage).where(OutboundMessage.id == row_id).values(
                lease_expires_at=func.clock_timestamp() - timedelta(seconds=1)))
        self.assertFalse(await self.worker.run_once())
        self.assertEqual(self.row(row_id).status, "unknown")
        self.gateway.send_text.assert_not_awaited()

    def test_stale_claim_cannot_prepare(self):
        from dataclasses import replace
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        row_id = self.enqueue()
        claim = self.claim()
        with self.factory.begin() as s:
            self.assertFalse(OutboxDispatchRepository(s).prepare_send(replace(claim, token=uuid4())))
        self.assertEqual(self.row(row_id).status, "sending")

    def test_expired_retry_is_not_claimed(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        row_id = self.enqueue()
        claim = self.claim()
        with self.factory.begin() as s:
            self.assertTrue(OutboxDispatchRepository(s).schedule_retry(claim, delay_seconds=60, error_code="test"))
        self.age(row_id)
        self.assertIsNone(self.claim())
        self.assertEqual(self.row(row_id).status, "expired")
        self.assertEqual(self.row(row_id).attempts, 1)
