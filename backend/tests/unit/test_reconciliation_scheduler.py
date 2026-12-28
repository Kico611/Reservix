import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

from services.postgres.runtime.reconciliation_scheduler import ReconciliationScheduler, LookupClaim
from integrations.whatsapp.v2.whapi_message_lookup import MessageLookupError
from integrations.whatsapp.v2.exceptions import CredentialError


class TestReconciliationScheduler(unittest.TestCase):
    def setUp(self):
        self.worker = ReconciliationScheduler(session_factory=None, channel_id=uuid4())
        self.worker._claim = Mock(return_value=LookupClaim(42, 1))
        self.worker._record_error = Mock()
        self.mock_service = patch('services.postgres.runtime.reconciliation_scheduler.DeliveryReconciliation').start()
        self.addCleanup(patch.stopall)
        self.service = self.mock_service.return_value
        self.service.preview.return_value = ('sent', 'accepted')

    def test_no_claim_no_lookup(self):
        self.worker._claim.return_value = None
        self.assertFalse(self.worker.run_once())
        self.mock_service.assert_not_called()

    def test_terminal_status_after_claim(self):
        self.service.preview.return_value = ('sent', 'read')
        self.assertTrue(self.worker.run_once())
        self.service.reconcile.assert_not_called()

    def test_lookup_once(self):
        self.assertTrue(self.worker.run_once())
        self.service.reconcile.assert_called_once_with(channel_id=self.worker.channel_id, outbox_id=42)
        self.worker._record_error.assert_not_called()

    def test_rate_limit_records_error(self):
        self.service.reconcile.side_effect = MessageLookupError('lookup_http_429')
        self.assertTrue(self.worker.run_once())
        self.service.reconcile.assert_called_once()
        self.worker._record_error.assert_called_once_with(LookupClaim(42, 1), 'lookup_http_429')

    def test_bad_credentials(self):
        self.service.reconcile.side_effect = CredentialError('test')
        self.assertTrue(self.worker.run_once())
        self.worker._record_error.assert_called_once_with(LookupClaim(42, 1), 'credential_unavailable')
