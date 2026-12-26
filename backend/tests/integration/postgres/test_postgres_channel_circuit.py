import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestChannelCircuit(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        from repositories.postgres import ChannelRepository
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        from repositories.postgres.outbox_repository import OutboxRepository
        self.s = SessionLocal()
        self.addCleanup(self.s.close)
        self.addCleanup(self.s.rollback)
        self.assertEqual(self.s.scalar(text("SELECT current_database()")), "reservix_dev")
        self.channels = ChannelRepository(self.s)
        self.a = self.channels.create(name="Circuit A", provider="whapi", provider_channel_id=str(uuid4()),
            phone_number="+38763000001", credential_ref="test", channel_type="shared", status="active").id
        self.b = self.channels.create(name="Circuit B", provider="whapi", provider_channel_id=str(uuid4()),
            phone_number="+38763000002", credential_ref="test", channel_type="shared", status="active").id
        self.circuit = ChannelCircuitRepository(self.s)
        self.dispatch = OutboxDispatchRepository(self.s)
        self.outbox = OutboxRepository(self.s)

    def enqueue(self, channel_id):
        return self.outbox.enqueue(channel_id=channel_id, inbound_message_id=str(uuid4()),
            recipient_type="phone", recipient_value="+38763001234", text="Test")

    def expire(self, channel_id):
        from sqlalchemy import func, update
        from models.channel_circuit import ChannelCircuit
        self.s.execute(update(ChannelCircuit).where(ChannelCircuit.channel_id == channel_id)
            .values(blocked_until=func.clock_timestamp()-timedelta(seconds=1)))

    def test_rate_limit_pauses_only_affected_channel(self):
        first = self.enqueue(self.a)
        second = self.enqueue(self.a)
        other = self.enqueue(self.b)
        claim = self.dispatch.claim_next(channel_id=self.a)
        self.assertEqual(claim.id, first.id)
        self.assertTrue(self.dispatch.mark_failed(claim, "http_429"))
        self.assertTrue(self.circuit.is_blocked(self.a))
        self.assertIsNone(self.dispatch.claim_next(channel_id=self.a))
        self.assertEqual(second.status, "pending")
        self.assertEqual(second.attempts, 0)
        self.assertEqual(self.dispatch.claim_next(channel_id=self.b).id, other.id)
        self.expire(self.a)
        self.assertEqual(self.dispatch.claim_next(channel_id=self.a).id, second.id)

    def test_manual_hold_is_not_shortened(self):
        self.assertTrue(self.circuit.record_error(self.a, "http_401"))
        self.assertFalse(self.circuit.record_error(self.a, "delivery_unknown"))
        self.assertFalse(self.circuit.record_error(self.a, "http_429"))
        self.assertTrue(self.circuit.is_blocked(self.a))
        self.assertTrue(self.circuit.clear(self.a))
        self.assertFalse(self.circuit.is_blocked(self.a))

    def test_shorter_pause_does_not_overwrite_rate_limit(self):
        self.assertTrue(self.circuit.record_error(self.a, "http_429"))
        self.assertFalse(self.circuit.record_error(self.a, "delivery_unknown"))
        self.assertTrue(self.circuit.record_error(self.a, "http_403"))
        self.assertTrue(self.circuit.is_blocked(self.a))

    def test_unknown_not_retried_and_stale_claim_cannot_open(self):
        from dataclasses import replace
        first = self.enqueue(self.a)
        second = self.enqueue(self.a)
        claim = self.dispatch.claim_next(channel_id=self.a)
        self.assertFalse(self.dispatch.mark_unknown(replace(claim, token=uuid4()), "delivery_unknown"))
        self.assertFalse(self.circuit.is_blocked(self.a))
        self.assertTrue(self.dispatch.mark_unknown(claim, "delivery_unknown"))
        self.assertTrue(self.circuit.is_blocked(self.a))
        self.expire(self.a)
        self.assertEqual(self.dispatch.claim_next(channel_id=self.a).id, second.id)
        self.s.refresh(first)
        self.assertEqual(first.status, "unknown")
        self.assertEqual(first.attempts, 1)

    def test_inactive_channel_does_not_consume_pending(self):
        row = self.enqueue(self.a)
        self.channels.set_status(self.a, "inactive")
        self.assertIsNone(self.dispatch.claim_next(channel_id=self.a))
        self.assertEqual(row.attempts, 0)
        self.channels.set_status(self.a, "active")
        self.assertEqual(self.dispatch.claim_next(channel_id=self.a).id, row.id)

    def test_rollback_circuit_update(self):
        with self.assertRaises(RuntimeError):
            with self.s.begin_nested():
                self.circuit.record_error(self.a, "http_429")
                raise RuntimeError("rollback")
        self.assertFalse(self.circuit.is_blocked(self.a))
