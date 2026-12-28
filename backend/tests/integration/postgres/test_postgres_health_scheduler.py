import os
import unittest
from datetime import timedelta
from uuid import uuid4
from unittest.mock import patch


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestHealthScheduler(unittest.TestCase):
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
            s.add(WhatsAppChannel(id=self.channel_id, name="Health schedule test", provider="whapi",
                provider_channel_id=str(uuid4()), phone_number="+38763000001", credential_ref="test",
                channel_type="shared", status="active"))
        self.addCleanup(self.cleanup_channel)
        self.scheduler = HealthScheduler(session_factory=self.factory, channel_id=self.channel_id)
        self.ok = HealthObservation(ChannelHealth.AUTH, 200)
        self.bad = HealthObservation(ChannelHealth.QR, 200)

    def cleanup_channel(self):
        from models.whatsapp_channel import WhatsAppChannel
        with self.factory.begin() as s:
            channel = s.get(WhatsAppChannel, self.channel_id)
            if channel is not None:
                s.delete(channel)

    def expire(self):
        from sqlalchemy import func, update
        from models.channel_health_schedule import ChannelHealthSchedule
        with self.factory.begin() as s:
            s.execute(update(ChannelHealthSchedule).where(ChannelHealthSchedule.channel_id == self.channel_id)
                .values(next_check_at=func.clock_timestamp()-timedelta(seconds=1)))

    def test_persist_and_skip_until_due(self):
        from models.channel_health import ChannelHealthState
        with patch.object(self.scheduler, "_observe", return_value=self.ok) as observe:
            self.assertTrue(self.scheduler.run_once())
            self.assertFalse(self.scheduler.run_once())
            observe.assert_called_once()
        with self.factory() as s:
            self.assertEqual(s.get(ChannelHealthState, self.channel_id).status, "AUTH")

    def test_lease_and_stale_completion(self):
        first = self.scheduler._claim()
        self.assertIsNotNone(first)
        self.assertIsNone(self.scheduler._claim())
        self.expire()
        second = self.scheduler._claim()
        self.assertIsNotNone(second)
        self.assertFalse(self.scheduler._complete(first, self.bad))
        self.assertTrue(self.scheduler._complete(second, self.ok))

    def test_blocked_channel_still_checked(self):
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        with self.factory.begin() as s:
            ChannelCircuitRepository(s).record_error(self.channel_id, "http_401")
        with patch.object(self.scheduler, "_observe", return_value=self.ok):
            self.assertTrue(self.scheduler.run_once())
        with self.factory() as s:
            self.assertTrue(ChannelCircuitRepository(s).is_blocked(self.channel_id))

    def test_suspended_channel_skipped(self):
        from models.whatsapp_channel import WhatsAppChannel
        with self.factory.begin() as s:
            s.get(WhatsAppChannel, self.channel_id).status = "suspended"
        with patch.object(self.scheduler, "_observe") as observe:
            self.assertFalse(self.scheduler.run_once())
            observe.assert_not_called()

    def test_suspension_during_request(self):
        from models.whatsapp_channel import WhatsAppChannel
        from models.channel_health import ChannelHealthState
        claim = self.scheduler._claim()
        with self.factory.begin() as s:
            s.get(WhatsAppChannel, self.channel_id).status = "suspended"
        self.assertFalse(self.scheduler._complete(claim, self.ok))
        with self.factory() as s:
            self.assertIsNone(s.get(ChannelHealthState, self.channel_id))
