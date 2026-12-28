"""Local PostgreSQL fixtures. All maintenance writes are rolled back after tests."""
import os
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestDatabaseMaintenance(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import func, select, text
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from models.whatsapp_channel import WhatsAppChannel
        from models.database_maintenance_state import DatabaseMaintenanceState
        from services.postgres.runtime.maintenance_scheduler import MaintenanceScheduler
        self.assertIn(engine.url.host, {"localhost", "127.0.0.1", "::1"})
        self.assertEqual(engine.url.database, "reservix_dev")
        self.engine = engine
        connection = engine.connect()
        self.addCleanup(connection.close)
        transaction = connection.begin()
        self.addCleanup(transaction.rollback)
        self.assertEqual(connection.scalar(text("SELECT current_database()")), "reservix_dev")
        self.factory = sessionmaker(bind=connection, autoflush=False, expire_on_commit=False,
                                    join_transaction_mode="create_savepoint")
        self.cid = uuid4()
        self.scheduler = MaintenanceScheduler(session_factory=self.factory, batch_size=2)
        with self.factory.begin() as s:
            self.now = s.scalar(select(func.clock_timestamp()))
            s.add(WhatsAppChannel(id=self.cid, name="Maintenance fixture", provider="whapi",
                provider_channel_id=str(uuid4()), phone_number="+38763000001", credential_ref="test",
                channel_type="shared", status="active"))
            state = s.get(DatabaseMaintenanceState, 1)
            self.assertIsNotNone(state)
            state.next_run_at = self.now - timedelta(seconds=1)

    def session_row(self, s, age, sender):
        from models.conversation_session import ConversationSession
        row = ConversationSession(id=uuid4(), channel_id=self.cid, sender_type="phone", sender=sender,
            expires_at=self.now - age, state="idle", context={})
        s.add(row)
        s.flush()
        return row.id

    def test_bounded_session_cleanup_preserves_recent(self):
        from core.maintenance_policy import cutoffs
        from models.conversation_session import ConversationSession
        from repositories.postgres.maintenance_repository import MaintenanceRepository
        with self.factory.begin() as s:
            oldest = self.session_row(s, timedelta(days=3), "+38763123451")
            old = self.session_row(s, timedelta(days=2), "+38763123452")
            recent = self.session_row(s, timedelta(hours=1), "+38763123453")
            active = self.session_row(s, -timedelta(minutes=1), "+38763123454")
            cutoff, _ = cutoffs(self.now)
            repo = MaintenanceRepository(s)
            self.assertEqual(repo.delete_sessions(cutoff=cutoff, limit=1, channel_id=self.cid), 1)
            s.expunge_all()
            self.assertIsNone(s.get(ConversationSession, oldest))
            self.assertIsNotNone(s.get(ConversationSession, old))
            self.assertEqual(repo.delete_sessions(cutoff=cutoff, limit=2, channel_id=self.cid), 1)
            s.expunge_all()
            self.assertIsNone(s.get(ConversationSession, old))
            self.assertIsNotNone(s.get(ConversationSession, recent))
            self.assertIsNotNone(s.get(ConversationSession, active))

    def test_bucket_cleanup_preserves_current_and_recent(self):
        from core.maintenance_policy import cutoffs
        from core.rate_limit_policy import minute_window
        from models.rate_limit_bucket import RateLimitBucket
        from repositories.postgres.maintenance_repository import MaintenanceRepository
        window, _ = minute_window(self.now)
        _, cutoff = cutoffs(self.now)
        with self.factory.begin() as s:
            for name, value in (("old", cutoff-1), ("boundary", cutoff), ("current", window)):
                s.add(RateLimitBucket(scope="inbound_sender", subject=f"{self.cid}:{name}",
                    channel_id=self.cid, window_start=value, used=1))
            s.flush()
            self.assertEqual(MaintenanceRepository(s).delete_buckets(cutoff_window=cutoff,
                channel_id=self.cid), 1)
            s.expunge_all()
            for name, present in (("old", False), ("boundary", True), ("current", True)):
                self.assertEqual(s.get(RateLimitBucket, ("inbound_sender", f"{self.cid}:{name}")) is not None, present)

    def test_expiration_preserves_unknown_and_fresh(self):
        from sqlalchemy import update
        from models.outbound_message import OutboundMessage
        from repositories.postgres.outbox_repository import OutboxRepository
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        with self.factory.begin() as s:
            repo = OutboxRepository(s)
            def enqueue():
                return repo.enqueue(channel_id=self.cid, inbound_message_id=str(uuid4()),
                    recipient_type="phone", recipient_value="+38763123456", text="Test").id
            old, unknown, fresh = enqueue(), enqueue(), enqueue()
            s.execute(update(OutboundMessage).where(OutboundMessage.id.in_([old, unknown]))
                      .values(expires_at=self.now-timedelta(minutes=1)))
            s.execute(update(OutboundMessage).where(OutboundMessage.id == unknown).values(status="unknown"))
            self.assertEqual(OutboxDispatchRepository(s).expire_pending(channel_id=self.cid), 1)
            s.expunge_all()
            self.assertEqual(s.get(OutboundMessage, old).status, "expired")
            self.assertEqual(s.get(OutboundMessage, unknown).status, "unknown")
            self.assertEqual(s.get(OutboundMessage, fresh).status, "pending")

    def test_checkpoint_persists_and_prevents_second_run(self):
        from core.maintenance_policy import MaintenanceCounts
        from models.database_maintenance_state import DatabaseMaintenanceState
        from repositories.postgres.maintenance_repository import MaintenanceRepository
        with self.factory() as s:
            before = s.get(DatabaseMaintenanceState, 1).run_count
        with patch.object(MaintenanceRepository, "perform", return_value=MaintenanceCounts(2, 1, 0)) as perform:
            self.assertEqual(self.scheduler.run_once(), MaintenanceCounts(2, 1, 0))
            self.assertIsNone(self.scheduler.run_once())
            perform.assert_called_once()
        with self.factory() as s:
            row = s.get(DatabaseMaintenanceState, 1)
            self.assertEqual(row.run_count, before+1)
            self.assertEqual(row.sessions_deleted, 2)
            self.assertEqual(row.buckets_deleted, 1)
            self.assertEqual(row.next_run_at-row.last_run_at, timedelta(minutes=1))

    def test_other_transaction_holding_advisory_lock_skips(self):
        from sqlalchemy import func, select
        from services.postgres.runtime.maintenance_scheduler import LOCK_KEY
        from repositories.postgres.maintenance_repository import MaintenanceRepository
        with self.engine.begin() as other:
            other.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(LOCK_KEY, 0))))
            with patch.object(MaintenanceRepository, "perform") as perform:
                self.assertIsNone(self.scheduler.run_once())
                perform.assert_not_called()

    def test_failure_rolls_back_cleanup_and_checkpoint(self):
        from models.conversation_session import ConversationSession
        from models.database_maintenance_state import DatabaseMaintenanceState
        from repositories.postgres.maintenance_repository import MaintenanceRepository
        with self.factory.begin() as s:
            row_id = self.session_row(s, timedelta(days=3), "+38763123451")
            before = s.get(DatabaseMaintenanceState, 1).run_count
        def fail(repo, *, now, limit):
            self.assertEqual(repo.delete_sessions(cutoff=self.now-timedelta(days=1), channel_id=self.cid), 1)
            raise RuntimeError("simulated failure")
        with patch.object(MaintenanceRepository, "perform", fail):
            with self.assertRaisesRegex(RuntimeError, "simulated failure"):
                self.scheduler.run_once()
        with self.factory() as s:
            self.assertIsNotNone(s.get(ConversationSession, row_id))
            self.assertEqual(s.get(DatabaseMaintenanceState, 1).run_count, before)

    def test_session_recreated_if_deleted_between_insert_and_lock(self):
        from sqlalchemy import delete
        from models.conversation_session import ConversationSession
        from repositories.postgres.session_repository import SessionRepository
        sender = "+38763123451"
        with self.factory.begin() as s:
            self.session_row(s, timedelta(days=2), sender)
            repo = SessionRepository(s)
            original = repo._get
            calls = 0
            def lookup(*args, **kwargs):
                nonlocal calls
                calls += 1
                if calls == 1:
                    # Simulate the exact gap in the upsert/read sequence.
                    s.execute(delete(ConversationSession).where(ConversationSession.channel_id == self.cid,
                        ConversationSession.sender == sender))
                    return None
                return original(*args, **kwargs)
            with patch.object(repo, "_get", side_effect=lookup):
                current = repo.get_or_create(self.cid, "phone", sender)
                self.assertEqual(calls, 2)
                self.assertGreater(current.expires_at, self.now)
                self.assertEqual(current.state, "idle")
