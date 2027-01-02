"""Real PostgreSQL advisory-lock semantics; development DB only."""
import os
import secrets
import unittest


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresDynamicSupervisorLease(unittest.TestCase):
    def setUp(self):
        from core.database import engine
        from core.runtime_environment import is_production
        from sqlalchemy import text
        self.assertFalse(is_production(), 'Never run this test in production')
        self.assertIn(engine.url.host, ('localhost', '127.0.0.1', '::1'))
        self.assertEqual(engine.url.database, 'reservix_dev')
        self.assertEqual(engine.url.get_backend_name(), 'postgresql')
        self.engine = engine
        with engine.connect() as connection:
            self.assertEqual(connection.scalar(text('SELECT current_database()')), 'reservix_dev')
        # Independent random positive bigint; never touch the runtime's real key.
        self.key = secrets.randbits(62) | (1 << 62)

    def test_ownership_release_and_peer_contention(self):
        from sqlalchemy import text
        from services.postgres.runtime.dynamic_supervisor_lease import owns_lock
        with self.engine.connect() as guard, self.engine.connect() as peer:
            try:
                pid = guard.scalar(text('SELECT pg_backend_pid()'))
                peer_pid = peer.scalar(text('SELECT pg_backend_pid()'))
                self.assertNotEqual(pid, peer_pid)
                self.assertTrue(guard.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': self.key}))
                self.assertTrue(owns_lock(guard, self.key, pid))
                self.assertFalse(owns_lock(guard, self.key, peer_pid))
                self.assertFalse(owns_lock(guard, self.key - 1, pid))
                self.assertFalse(peer.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': self.key}))
                peer.commit()
                self.assertTrue(guard.scalar(text('SELECT pg_advisory_unlock(:key)'), {'key': self.key}))
                self.assertFalse(owns_lock(guard, self.key, pid))
                self.assertTrue(peer.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': self.key}))
                self.assertTrue(owns_lock(peer, self.key, peer_pid))
            finally:
                # Physical sessions must never return to the pool holding locks.
                guard.invalidate()
                peer.invalidate()

    def test_invalidated_session_not_reused(self):
        from sqlalchemy import text
        from services.postgres.runtime.dynamic_supervisor_lease import owns_lock
        with self.engine.connect() as guard, self.engine.connect() as peer:
            try:
                pid = guard.scalar(text('SELECT pg_backend_pid()'))
                self.assertTrue(guard.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': self.key}))
                self.assertTrue(owns_lock(guard, self.key, pid))
                guard.invalidate()
                self.assertFalse(owns_lock(guard, self.key, pid))
                # Invalidation closes the original physical session. PostgreSQL
                # may need a short interval to process connection termination.
                import time
                acquired = False
                for _ in range(20):
                    acquired = peer.scalar(text('SELECT pg_try_advisory_lock(:key)'), {'key': self.key})
                    peer.commit()
                    if acquired:
                        break
                    time.sleep(.05)
                self.assertTrue(acquired, 'Original advisory lock was not released')
                self.assertTrue(guard.invalidated)
            finally:
                guard.invalidate()
                peer.invalidate()
