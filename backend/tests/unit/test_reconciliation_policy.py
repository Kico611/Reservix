import unittest
from datetime import datetime, timedelta, timezone
from services.postgres.messaging.reconciliation_policy import next_check, channel_pause, MAX_ATTEMPTS


class TestReconciliationPolicy(unittest.TestCase):
    def test_bounded_delays(self):
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(MAX_ATTEMPTS, 3)
        for attempt, minutes in enumerate((5, 30, 120), 1):
            self.assertEqual(next_check(now, attempt), now + timedelta(minutes=minutes))

    def test_invalid_attempt(self):
        for attempt in (0, 4):
            with self.assertRaises(ValueError):
                next_check(datetime.now(timezone.utc), attempt)

    def test_channel_pause(self):
        for code in ('lookup_http_429', 'lookup_http_401', 'lookup_http_403', 'credential_unavailable'):
            self.assertEqual(channel_pause(code), timedelta(minutes=15))
        for code in ('lookup_http_500', 'lookup_http_503', 'lookup_network_error'):
            self.assertEqual(channel_pause(code), timedelta(minutes=5))
        self.assertIsNone(channel_pause('lookup_http_404'))
