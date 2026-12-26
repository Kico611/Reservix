import unittest
from datetime import datetime, timedelta, timezone
from core.inbound_freshness_policy import freshness_reason


class TestInboundFreshnessPolicy(unittest.TestCase):
    now = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)

    def test_fresh_and_boundary(self):
        self.assertIsNone(freshness_reason(self.now, self.now))
        self.assertIsNone(freshness_reason(self.now - timedelta(seconds=299), self.now))
        self.assertEqual(freshness_reason(self.now - timedelta(minutes=5), self.now), "stale")

    def test_future_skew(self):
        self.assertIsNone(freshness_reason(self.now + timedelta(seconds=30), self.now))
        self.assertEqual(freshness_reason(self.now + timedelta(seconds=31), self.now), "future_timestamp")

    def test_invalid_timestamp(self):
        self.assertEqual(freshness_reason(self.now.replace(tzinfo=None), self.now), "invalid_timestamp")
        self.assertEqual(freshness_reason(None, self.now), "invalid_timestamp")
        with self.assertRaises(ValueError):
            freshness_reason(self.now, self.now.replace(tzinfo=None))

    def test_offset_normalized(self):
        self.assertIsNone(freshness_reason(self.now.astimezone(timezone(timedelta(hours=1))), self.now))
