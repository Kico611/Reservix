import os
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestChannelRecovery(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from models.whatsapp_channel import WhatsAppChannel
        from services.postgres.runtime.health_scheduler import HealthScheduler
        from integrations.whatsapp.v2.whapi_channel_health import ChannelHealth, HealthObservation
        self.assertIn(engine.url.host, {"localhost", "127.0.0.1", "::1"})
        self.factory = SessionLocal
        self.channel_id = uuid4()
        with self.factory.begin() as s:
            self.assertEqual(s.scalar(text("SELECT current_database()")), "reservix_dev")
            s.add(WhatsAppChannel(id=self.channel_id, name="Recovery test", provider="whapi",
                provider_channel_id=str(uuid4()), phone_number="+38763000001", credential_ref="test",
                channel_type="shared", status="active"))
        self.addCleanup(self.cleanup_channel)
        self.scheduler = HealthScheduler(session_factory=self.factory, channel_id=self.channel_id)
        self.ok = HealthObservation(ChannelHealth.AUTH, 200)
        self.bad = HealthObservation(ChannelHealth.QR, 200)
        self.network = HealthObservation(ChannelHealth.UNKNOWN, error_code="health_network_error")
        self.rate = HealthObservation(ChannelHealth.UNKNOWN, 429, "health_http_429")

    def cleanup_channel(self):
        from sqlalchemy import delete
        from models.whatsapp_channel import WhatsAppChannel
        from models.outbound_message import OutboundMessage
        with self.factory.begin() as s:
            s.execute(delete(OutboundMessage).where(OutboundMessage.channel_id == self.channel_id))
            s.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id == self.channel_id))

    def due(self):
        from sqlalchemy import func, update
        from models.channel_health_schedule import ChannelHealthSchedule
        with self.factory.begin() as s:
            s.execute(update(ChannelHealthSchedule).where(ChannelHealthSchedule.channel_id == self.channel_id)
                      .values(next_check_at=func.clock_timestamp()-timedelta(seconds=1)))

    def observe(self, observation):
        self.due()
        with patch.object(self.scheduler, "_observe", return_value=observation):
            self.assertTrue(self.scheduler.run_once())

    def blocked(self):
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        with self.factory() as s:
            return ChannelCircuitRepository(s).is_blocked(self.channel_id)

    def incident(self):
        from sqlalchemy import select
        from models.channel_health_incident import ChannelHealthIncident
        with self.factory() as s:
            return s.scalar(select(ChannelHealthIncident).where(ChannelHealthIncident.channel_id == self.channel_id,
                ChannelHealthIncident.closed_at.is_(None)))

    def enqueue(self):
        from repositories.postgres.outbox_repository import OutboxRepository
        with self.factory.begin() as s:
            return OutboxRepository(s).enqueue(channel_id=self.channel_id, inbound_message_id=str(uuid4()),
                recipient_type="phone", recipient_value="+38763123456", text="Test").id

    def claim(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        with self.factory.begin() as s:
            return OutboxDispatchRepository(s).claim_next(channel_id=self.channel_id)

    def test_transient_and_two_successes(self):
        self.observe(self.network)
        self.assertFalse(self.blocked())
        self.observe(self.network)
        self.assertTrue(self.blocked())
        self.observe(self.ok)
        self.assertTrue(self.blocked())
        self.assertEqual(self.incident().success_streak, 1)
        self.observe(self.ok)
        self.assertFalse(self.blocked())
        from sqlalchemy import select
        from models.channel_health_incident import ChannelHealthIncident
        with self.factory() as s:
            self.assertIsNotNone(s.scalar(select(ChannelHealthIncident).where(
                ChannelHealthIncident.channel_id == self.channel_id)).closed_at)

    def test_failure_resets_streak(self):
        self.observe(self.bad)
        self.observe(self.ok)
        self.observe(self.network)
        self.assertEqual(self.incident().success_streak, 0)
        self.observe(self.ok)
        self.assertTrue(self.blocked())

    def test_manual_hold_not_removed(self):
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        with self.factory.begin() as s:
            ChannelCircuitRepository(s).record_error(self.channel_id, "http_401")
        self.observe(self.bad)
        self.observe(self.ok)
        self.observe(self.ok)
        self.assertIsNone(self.incident())
        self.assertTrue(self.blocked())

    def test_qr_and_pending_fifo(self):
        row = self.enqueue()
        self.observe(self.bad)
        self.assertTrue(self.incident().intervention_required)
        self.assertIsNone(self.claim())
        self.observe(self.ok)
        self.observe(self.ok)
        self.assertEqual(self.claim().id, row)

    def test_claimed_message_deferred_when_health_changes(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        from models.outbound_message import OutboundMessage
        row_id = self.enqueue()
        claim = self.claim()
        self.observe(self.bad)
        with self.factory.begin() as s:
            self.assertFalse(OutboxDispatchRepository(s).prepare_send(claim))
        with self.factory() as s:
            row = s.get(OutboundMessage, row_id)
            self.assertEqual(row.status, "pending")
            self.assertIsNone(row.claim_token)

    def test_rate_cooldown_cannot_be_bypassed(self):
        self.observe(self.rate)
        self.assertTrue(self.blocked())
        self.observe(self.ok)
        self.assertEqual(self.incident().success_streak, 0)
        from sqlalchemy import func, update
        from models.channel_health_incident import ChannelHealthIncident
        with self.factory.begin() as s:
            s.execute(update(ChannelHealthIncident).where(ChannelHealthIncident.channel_id == self.channel_id)
                      .values(cooldown_until=func.clock_timestamp()-timedelta(seconds=1)))
        self.observe(self.ok)
        self.assertTrue(self.blocked())
        self.observe(self.ok)
        self.assertFalse(self.blocked())

    def test_suspended_and_stale_claim_cannot_recover(self):
        from models.whatsapp_channel import WhatsAppChannel
        self.observe(self.bad)
        self.due()
        claim = self.scheduler._claim()
        with self.factory.begin() as s:
            s.get(WhatsAppChannel, self.channel_id).status = "suspended"
        self.assertFalse(self.scheduler._complete(claim, self.ok))
        self.assertTrue(self.blocked())
        self.assertEqual(self.incident().success_streak, 0)

    def test_expired_message_not_sent_after_recovery(self):
        from sqlalchemy import func, update
        from models.outbound_message import OutboundMessage
        row_id = self.enqueue()
        self.observe(self.bad)
        with self.factory.begin() as s:
            s.execute(update(OutboundMessage).where(OutboundMessage.id == row_id)
                      .values(expires_at=func.clock_timestamp()-timedelta(seconds=1)))
        self.observe(self.ok)
        self.observe(self.ok)
        self.assertIsNone(self.claim())
        with self.factory() as s:
            self.assertEqual(s.get(OutboundMessage, row_id).status, "expired")
