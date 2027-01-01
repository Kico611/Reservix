import os
import unittest
from uuid import uuid4, UUID
import test_postgres_workspaces as fixtures


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformChannelDrafts(unittest.TestCase):
    def setUp(self):
        fixtures.TestPostgresWorkspaces.setUp(self)
        from services.postgres.admin.platform_channels import PlatformChannelService
        self.channels = PlatformChannelService(self.factory)
        self.name = 'Draft ' + uuid4().hex
        self.phone = '+12025550199'
        self.provider_id = 'TEST-' + uuid4().hex

    def create(self, token=None, **changes):
        data = dict(name=self.name, phone_number=self.phone, provider_channel_id=self.provider_id, channel_type='shared')
        data.update(changes)
        return self.channels.create_draft(self.super_token if token is None else token, **data)

    def test_create_inactive_and_audit(self):
        from models import WhatsAppChannel, SalonChannel
        from models.platform_event import PlatformEvent
        from sqlalchemy import select, func
        from services.postgres.admin.platform_salons import LifecycleConflict
        row = self.create()
        uid = UUID(row['id'])
        self.assertEqual(row['status'], 'inactive')
        self.assertEqual(row['channel_type'], 'shared')
        self.assertNotIn('provider_channel_id', row)
        self.assertNotIn('credential_ref', row)
        with self.factory() as s:
            c = s.get(WhatsAppChannel, uid)
            self.assertEqual(c.status, 'inactive')
            self.assertEqual(c.provider, 'whapi')
            self.assertEqual(c.provider_channel_id, self.provider_id)
            self.assertEqual(c.credential_ref, 'env:' + row['setup']['token_env'])
            self.assertEqual(s.scalar(select(func.count()).select_from(SalonChannel).where(SalonChannel.channel_id == uid)), 0)
            self.assertEqual(s.scalar(select(func.count()).select_from(PlatformEvent).where(PlatformEvent.entity_id == uid, PlatformEvent.action == 'channel_created')), 1)
        listed = next(c for c in self.channels.list_all(self.super_token)['channels'] if c['id'] == row['id'])
        self.assertEqual(listed['setup'], row['setup'])
        with self.assertRaises(LifecycleConflict) as e:
            self.channels.link(self.super_token, uid, self.s1)
        self.assertEqual(e.exception.code, 'inactive_scope')

    def test_duplicate_provider_and_phone(self):
        from services.postgres.admin.platform_salons import LifecycleConflict
        self.create(channel_type='dedicated')
        for changes, code in [(dict(phone_number='+12025550198'), 'duplicate_provider_id'),
                              (dict(provider_channel_id='OTHER-'+uuid4().hex), 'duplicate_phone')]:
            with self.subTest(code=code), self.assertRaises(LifecycleConflict) as e:
                self.create(**changes)
            self.assertEqual(e.exception.code, code)

    def test_permissions_and_invalid_data(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        for token in (self.owner_token, self.worker_token, self.empty_token):
            with self.assertRaises(AccessDenied):
                self.create(token)
        with self.assertRaises(AuthenticationRequired):
            self.channels.create_draft(None, name=self.name, phone_number=self.phone,
                                       provider_channel_id=self.provider_id, channel_type='shared')
        with self.assertRaises(ValueError):
            self.create(phone_number='bad')
