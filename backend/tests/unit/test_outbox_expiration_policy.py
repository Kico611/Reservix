import unittest
from datetime import datetime, timedelta, timezone
from core.outbox_expiration_policy import expiry_deadline


class TestOutboxExpirationPolicy(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 26, tzinfo=timezone.utc)

    def test_menu_five_minutes(self):
        self.assertEqual(expiry_deadline(self.now, short_lived=True), self.now + timedelta(minutes=5))

    def test_reply_ten_minutes(self):
        self.assertEqual(expiry_deadline(self.now, short_lived=False), self.now + timedelta(minutes=10))

    def test_explicit_deadline(self):
        deadline = self.now + timedelta(hours=2)
        self.assertEqual(expiry_deadline(self.now, short_lived=False, explicit=deadline), deadline)

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            expiry_deadline(self.now, short_lived=False, explicit=self.now.replace(tzinfo=None))
