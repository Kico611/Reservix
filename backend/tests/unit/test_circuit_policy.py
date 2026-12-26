import unittest
from datetime import timedelta
from integrations.whatsapp.v2.circuit_policy import pause_for_error


class TestCircuitPolicy(unittest.TestCase):
    def test_rate_limit(self):
        for code in ("http_429", "lookup_http_429"):
            self.assertEqual(pause_for_error(code).duration, timedelta(minutes=15))

    def test_credentials_manual(self):
        for code in ("http_401", "http_403", "CredentialError", "lookup_http_401",
                     "credential_unavailable", "UnsupportedProviderError"):
            self.assertIsNone(pause_for_error(code).duration)

    def test_ambiguous(self):
        for code in ("delivery_unknown", "invalid_send_result", "lookup_network_error", "lookup_http_503"):
            self.assertEqual(pause_for_error(code).duration, timedelta(minutes=1))

    def test_message_specific_no_pause(self):
        for code in ("http_400", "http_404", "InvalidRecipientError", "reminder_not_eligible",
                     "claim_too_old", "worker_cancelled", "lookup_http_404"):
            self.assertIsNone(pause_for_error(code))
