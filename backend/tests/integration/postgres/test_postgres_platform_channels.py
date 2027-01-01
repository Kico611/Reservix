import os
import unittest
from uuid import uuid4
from test_postgres_workspaces import TestPostgresWorkspaces as _Fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformChannels(unittest.TestCase):
    _workspace_setup = _Fixture.setUp

    def setUp(self):
        self._workspace_setup()
        from repositories.postgres.channel_repository import ChannelRepository
        from services.postgres.admin.platform_channels import PlatformChannelService
        self.channels = PlatformChannelService(self.factory)
        with self.factory.begin() as session:
            repo = ChannelRepository(session)
            def create(kind, status='active'):
                return repo.create(name=kind, provider='whapi', provider_channel_id=uuid4().hex,
                    phone_number='+38760000000', credential_ref='env:RESERVIX_WHATSAPP_TEST',
                    channel_type=kind, status=status).id
            self.shared = create('shared')
            self.dedicated = create('dedicated')
            self.inactive = create('shared','inactive')

    def test_permissions_and_no_credentials(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        for token in (self.owner_token,self.worker_token,self.empty_token):
            with self.assertRaises(AccessDenied):
                self.channels.list_all(token)
            with self.assertRaises(AccessDenied):
                self.channels.link(token,self.shared,self.s1)
        with self.assertRaises(AuthenticationRequired):
            self.channels.list_all(None)
        rows=self.channels.list_all(self.super_token)['channels']
        self.assertTrue(any(r['id']==str(self.shared) for r in rows))
        for row in rows:
            self.assertNotIn('credential_ref',row)
            self.assertNotIn('provider_channel_id',row)

    def test_shared_and_idempotency(self):
        from sqlalchemy import select,func
        from models.platform_event import PlatformEvent
        from repositories.postgres.channel_repository import ChannelRepository
        from services.postgres.admin.platform_salons import LifecycleConflict
        for salon in (self.s1,self.foreign):
            self.channels.link(self.super_token,self.shared,salon)
        self.channels.link(self.super_token,self.shared,self.s1)
        with self.assertRaises(LifecycleConflict) as exc:
            self.channels.link(self.super_token,self.dedicated,self.s1)
        self.assertEqual(exc.exception.code,'salon_already_linked')
        with self.factory() as session:
            self.assertEqual({s.id for s in ChannelRepository(session).get_active_salons(self.shared)}, {self.s1,self.foreign})
            self.assertEqual(session.scalar(select(func.count()).select_from(PlatformEvent).where(
                PlatformEvent.entity_id==self.shared,PlatformEvent.action=='salon_linked')),2)

    def test_dedicated_and_inactive(self):
        from services.postgres.admin.platform_salons import LifecycleConflict
        self.channels.link(self.super_token,self.dedicated,self.s1)
        for channel,code in [(self.dedicated,'dedicated_occupied'),(self.inactive,'inactive_scope')]:
            with self.assertRaises(LifecycleConflict) as exc:
                self.channels.link(self.super_token,channel,self.s2)
            self.assertEqual(exc.exception.code,code)

    def test_pending_outbox_blocks_without_deleting(self):
        from repositories.postgres.outbox_repository import OutboxRepository
        from models import OutboundMessage
        from services.postgres.admin.platform_salons import LifecycleConflict
        with self.factory.begin() as session:
            row=OutboxRepository(session).enqueue(channel_id=self.shared,inbound_message_id=uuid4().hex,
                recipient_type='phone',recipient_value='+38760000000',text='Test only')
            row_id=row.id
        with self.assertRaises(LifecycleConflict) as exc:
            self.channels.link(self.super_token,self.shared,self.s1)
        self.assertEqual(exc.exception.code,'channel_outbox_busy')
        with self.factory() as session:
            self.assertEqual(session.get(OutboundMessage,row_id).status,'pending')

    def test_historical_assignment_requires_separate_migration(self):
        from repositories.postgres.channel_repository import ChannelRepository
        from services.postgres.admin.platform_salons import LifecycleConflict
        with self.factory.begin() as session:
            repo=ChannelRepository(session)
            repo.link_salon(tenant_id=self.a,salon_id=self.s1,channel_id=self.dedicated)
            repo.unlink_salon(tenant_id=self.a,salon_id=self.s1,channel_id=self.dedicated)
        with self.assertRaises(LifecycleConflict) as exc:
            self.channels.link(self.super_token,self.shared,self.s1)
        self.assertEqual(exc.exception.code,'salon_already_linked')
        with self.assertRaises(LifecycleConflict) as exc:
            self.channels.link(self.super_token,self.dedicated,self.s2)
        self.assertEqual(exc.exception.code,'dedicated_occupied')


del _Fixture
