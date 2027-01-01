import os
import unittest
from unittest.mock import patch
from uuid import uuid4
import test_postgres_workspaces as fixtures


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformChannelCheck(unittest.TestCase):
    def setUp(self):
        fixtures.TestPostgresWorkspaces.setUp(self)
        from repositories.postgres.channel_repository import ChannelRepository
        from services.postgres.admin.platform_channels import PlatformChannelService
        self.service = PlatformChannelService(self.factory)
        self.env_name = 'RESERVIX_WHATSAPP_TEST_' + uuid4().hex.upper()
        with self.factory.begin() as session:
            channel = ChannelRepository(session).create(name='Check test', provider='whapi',
                provider_channel_id=uuid4().hex, phone_number='+12025550199',
                credential_ref='env:' + self.env_name, channel_type='shared', status='inactive')
            self.cid = channel.id

    def test_only_superadmin_and_no_provider_io_for_denied(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        with patch('core.platform_channel_check.probe') as check:
            for token in (self.owner_token, self.worker_token, self.empty_token):
                with self.assertRaises(AccessDenied):
                    self.service.check_configuration(token, self.cid)
            with self.assertRaises(AuthenticationRequired):
                self.service.check_configuration(None, self.cid)
            check.assert_not_called()

    def test_missing_credentials_and_no_state_mutation(self):
        from models import WhatsAppChannel
        from core.platform_channel_check import CHECK_SLOTS
        with patch.dict(os.environ, {self.env_name:''}):
            result = self.service.check_configuration(self.super_token, self.cid)
        self.assertFalse(result['configuration_verified'])
        self.assertEqual(result['checks']['token'], 'missing_or_invalid')
        self.assertFalse(result['activation_available'])
        with self.factory() as session:
            self.assertEqual(session.get(WhatsAppChannel, self.cid).status, 'inactive')
        # Slot is released even after a successful check.
        self.assertTrue(CHECK_SLOTS.acquire(blocking=False))
        CHECK_SLOTS.release()
