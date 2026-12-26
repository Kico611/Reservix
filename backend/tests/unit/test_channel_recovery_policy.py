import unittest
from datetime import timedelta
from types import SimpleNamespace
from core.channel_recovery_policy import failure_policy


class TestRecoveryPolicy(unittest.TestCase):
    def observation(self, status="UNKNOWN", http=None, code=None):
        return SimpleNamespace(status=SimpleNamespace(value=status), http_status=http, error_code=code)

    def test_transient_requires_two_failures(self):
        o = self.observation(code="health_network_error")
        self.assertFalse(failure_policy(o, 1)[0])
        self.assertTrue(failure_policy(o, 2)[0])

    def test_qr_requires_intervention(self):
        self.assertEqual(failure_policy(self.observation("QR", 200), 1), (True, True, "health_qr", None))

    def test_rate_limit(self):
        self.assertEqual(failure_policy(self.observation(http=429), 1),
                         (True, False, "health_http_429", timedelta(minutes=15)))

    def test_auth_and_identity_failures(self):
        for o in (self.observation(http=401), self.observation(http=403),
                  self.observation(code="credential_unavailable"), self.observation(code="channel_identity_mismatch")):
            self.assertEqual(failure_policy(o, 1)[:2], (True, True))

    def test_stop_and_sync_error(self):
        for status in ("STOP", "SYNC_ERROR"):
            self.assertEqual(failure_policy(self.observation(status, 200), 1)[:2], (True, False))
