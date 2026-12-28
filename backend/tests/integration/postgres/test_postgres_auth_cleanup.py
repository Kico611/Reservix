import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresAuthCleanup(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import func, select, text
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from models import User
        self.assertIn(engine.url.host, ('localhost', '127.0.0.1', '::1'))
        self.assertEqual(engine.url.database, 'reservix_dev')
        conn = engine.connect()
        self.addCleanup(conn.close)
        tx = conn.begin()
        self.addCleanup(tx.rollback)
        self.assertEqual(conn.scalar(text('SELECT current_database()')), 'reservix_dev')
        self.factory = sessionmaker(bind=conn, autoflush=False, expire_on_commit=False, join_transaction_mode='create_savepoint')
        with self.factory.begin() as s:
            self.now = s.scalar(select(func.clock_timestamp()))
            self.ids = [uuid4() for _ in range(3)]
            s.add_all(User(id=uid, email=f'{uid.hex}@example.com') for uid in self.ids)

    def test_expired_sessions_bounded_and_active_preserved(self):
        from models import AuthSession
        from services.auth.session_policy import issue_token, token_digest
        from repositories.postgres.auth_cleanup_repository import AuthCleanupRepository
        with self.factory.begin() as s:
            keys = [token_digest(issue_token()) for _ in range(3)]
            for k, offset in zip(keys, (-2, -1, 1)):
                s.add(AuthSession(token_digest=k, user_id=self.ids[0], created_at=self.now-timedelta(days=1),
                                  expires_at=self.now+timedelta(hours=offset)))
            s.flush()
            repo = AuthCleanupRepository(s)
            self.assertEqual(repo.delete_sessions(now=self.now, limit=1, user_id=self.ids[0]), 1)
            s.expunge_all()
            self.assertIsNone(s.get(AuthSession, keys[0]))
            self.assertIsNotNone(s.get(AuthSession, keys[1]))
            self.assertEqual(repo.delete_sessions(now=self.now, limit=2, user_id=self.ids[0]), 1)
            s.expunge_all()
            self.assertIsNone(s.get(AuthSession, keys[1]))
            self.assertIsNotNone(s.get(AuthSession, keys[2]))

    def test_setup_cleanup_preserves_active_and_audit(self):
        from models import PasswordSetup, AuthAccountEvent, User
        from services.auth.session_policy import issue_token, token_digest
        from repositories.postgres.auth_cleanup_repository import AuthCleanupRepository
        with self.factory.begin() as s:
            for uid, offset in zip(self.ids, (-1, 0, 1)):
                s.add(PasswordSetup(user_id=uid, token_digest=token_digest(issue_token()),
                                    created_at=self.now-timedelta(hours=2), expires_at=self.now+timedelta(hours=offset)))
            event = AuthAccountEvent(actor_id=self.ids[0], target_id=self.ids[0], action='account_created')
            s.add(event)
            s.flush()
            eid = event.id
            repo = AuthCleanupRepository(s)
            for uid, expected in zip(self.ids, (1, 1, 0)):
                self.assertEqual(repo.delete_setups(now=self.now, limit=1, user_id=uid), expected)
            s.expunge_all()
            self.assertIsNone(s.get(PasswordSetup, self.ids[0]))
            self.assertIsNone(s.get(PasswordSetup, self.ids[1]))
            self.assertIsNotNone(s.get(PasswordSetup, self.ids[2]))
            self.assertIsNotNone(s.get(AuthAccountEvent, eid))
            for uid in self.ids:
                self.assertIsNotNone(s.get(User, uid))

    def test_cleanup_checkpoint_counts(self):
        from unittest.mock import patch
        from models.database_maintenance_state import DatabaseMaintenanceState
        from services.postgres.runtime.maintenance_scheduler import MaintenanceScheduler
        from repositories.postgres.maintenance_repository import MaintenanceRepository
        from core.maintenance_policy import MaintenanceCounts
        with self.factory.begin() as s:
            state = s.get(DatabaseMaintenanceState, 1)
            state.next_run_at = self.now-timedelta(seconds=1)
        counts = MaintenanceCounts(auth_sessions_deleted=2, password_setups_deleted=1)
        scheduler = MaintenanceScheduler(session_factory=self.factory, batch_size=2)
        with patch.object(MaintenanceRepository, 'perform', return_value=counts):
            self.assertEqual(scheduler.run_once(), counts)
            self.assertIsNone(scheduler.run_once())
        with self.factory() as s:
            state = s.get(DatabaseMaintenanceState, 1)
            self.assertEqual(state.auth_sessions_deleted, 2)
            self.assertEqual(state.password_setups_deleted, 1)
            self.assertEqual(state.next_run_at-state.last_run_at, timedelta(minutes=1))
