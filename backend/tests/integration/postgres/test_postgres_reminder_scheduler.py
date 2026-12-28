import os
import unittest
from uuid import uuid4
from unittest.mock import Mock


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL integration tests are disabled')
class TestPostgresReminderScheduler(unittest.TestCase):
    def setUp(self):
        from core.database import SessionLocal
        from sqlalchemy import text
        self.factory = SessionLocal
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text('SELECT current_database()')), 'reservix_dev')

    def test_two_connections_same_channel_lock(self):
        from sqlalchemy import text
        from services.postgres.runtime.reminder_scheduler import ReminderScheduler, try_channel_lock
        channel = uuid4()
        scheduler = ReminderScheduler(session_factory=self.factory, channel_id=channel)
        scheduler._enqueue = Mock(return_value=[])
        with self.factory.begin() as first:
            self.assertTrue(try_channel_lock(first, channel))
            self.assertEqual(scheduler._tick(), 0)
            scheduler._enqueue.assert_not_called()
            with self.factory.begin() as second:
                self.assertNotEqual(first.scalar(text('SELECT pg_backend_pid()')),
                                    second.scalar(text('SELECT pg_backend_pid()')))
                self.assertFalse(try_channel_lock(second, channel))
                self.assertTrue(try_channel_lock(second, uuid4()))
        self.assertEqual(scheduler._tick(), 0)
        scheduler._enqueue.assert_called_once()

    def test_rollback_releases_lock(self):
        from services.postgres.runtime.reminder_scheduler import try_channel_lock
        channel = uuid4()
        with self.assertRaisesRegex(RuntimeError, 'rollback test'):
            with self.factory.begin() as session:
                self.assertTrue(try_channel_lock(session, channel))
                raise RuntimeError('rollback test')
        with self.factory.begin() as session:
            self.assertTrue(try_channel_lock(session, channel))
