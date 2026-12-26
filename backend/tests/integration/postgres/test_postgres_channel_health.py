import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestChannelHealth(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from repositories.postgres import ChannelRepository
        from repositories.postgres.channel_health_repository import ChannelHealthRepository
        from integrations.whatsapp.v2.whapi_channel_health import ChannelHealth, HealthObservation
        self.assertIn(engine.url.host, {"localhost", "127.0.0.1", "::1"})
        self.s = SessionLocal()
        self.addCleanup(self.s.close)
        self.addCleanup(self.s.rollback)
        self.assertEqual(self.s.scalar(text("SELECT current_database()")), "reservix_dev")
        channels = ChannelRepository(self.s)
        self.a = channels.create(name="Health A", provider="whapi", provider_channel_id=str(uuid4()),
            phone_number="+38763000001", credential_ref="test", channel_type="shared", status="active").id
        self.b = channels.create(name="Health B", provider="whapi", provider_channel_id=str(uuid4()),
            phone_number="+38763000002", credential_ref="test", channel_type="shared", status="active").id
        self.repo = ChannelHealthRepository(self.s)
        self.t = datetime.now(timezone.utc)
        self.ok = HealthObservation(ChannelHealth.AUTH, 200)
        self.bad = HealthObservation(ChannelHealth.QR, 200)

    def record(self, observation, seconds=0, channel=None):
        return self.repo.record(channel or self.a, observation, checked_at=self.t+timedelta(seconds=seconds))

    def test_failures_and_recovery(self):
        self.assertTrue(self.record(self.ok))
        self.assertTrue(self.record(self.bad, 1))
        self.assertTrue(self.record(self.bad, 2))
        row = self.repo.get(self.a)
        self.assertEqual(row.consecutive_failures, 2)
        self.assertEqual(row.unhealthy_since, self.t+timedelta(seconds=1))
        self.assertEqual(row.last_success_at, self.t)
        self.assertTrue(self.record(self.ok, 3))
        row = self.repo.get(self.a)
        self.assertEqual(row.consecutive_failures, 0)
        self.assertIsNone(row.unhealthy_since)
        self.assertEqual(row.last_failure_at, self.t+timedelta(seconds=2))

    def test_stale_and_duplicate_observations(self):
        self.assertTrue(self.record(self.ok, 2))
        self.assertFalse(self.record(self.bad, 1))
        self.assertFalse(self.record(self.bad, 2))
        self.assertEqual(self.repo.get(self.a).status, "AUTH")

    def test_isolation(self):
        self.record(self.bad)
        self.record(self.ok, channel=self.b)
        self.assertEqual(self.repo.get(self.a).status, "QR")
        self.assertEqual(self.repo.get(self.b).status, "AUTH")

    def test_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.s.begin_nested():
                self.record(self.bad)
                raise RuntimeError("rollback")
        self.assertIsNone(self.repo.get(self.a))

    def test_untrusted_error(self):
        from integrations.whatsapp.v2.whapi_channel_health import ChannelHealth, HealthObservation
        self.record(HealthObservation(ChannelHealth.UNKNOWN, 200, "secret test value"))
        self.assertEqual(self.repo.get(self.a).last_error_code, "health_error")

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            self.repo.record(self.a, self.ok, checked_at=self.t.replace(tzinfo=None))
