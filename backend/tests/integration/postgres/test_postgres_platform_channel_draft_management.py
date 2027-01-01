import unittest
import os
from uuid import UUID, uuid4
import test_postgres_platform_channel_drafts as fixtures


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformChannelDraftManagement(unittest.TestCase):
    def setUp(self):
        fixtures.TestPlatformChannelDrafts.setUp(self)
        self.phone = '+1202555' + str(uuid4().int % 10000000).zfill(7)
        # Use a random valid phone to avoid conflicts with the manually created test draft.
        self.row = fixtures.TestPlatformChannelDrafts.create(self)
        self.uid = UUID(self.row['id'])

    def listed(self):
        return next(c for c in self.channels.list_all(self.super_token)['channels'] if c['id'] == str(self.uid))

    def test_edit_delete_and_audit(self):
        from sqlalchemy import select
        from models import WhatsAppChannel
        from models.platform_event import PlatformEvent
        row = self.listed()
        self.assertTrue(row['draft_editable'])
        self.assertEqual(row['draft_provider_id'], self.provider_id)
        self.channels.change_draft(self.super_token, self.uid, version=row['version'], name='Edited',
            phone_number=self.phone, provider_channel_id='EDIT-'+uuid4().hex, channel_type='dedicated')
        after = self.listed()
        self.assertEqual(after['name'], 'Edited')
        self.assertEqual(after['channel_type'], 'dedicated')
        self.assertEqual(after['setup'], row['setup'])
        self.channels.change_draft(self.super_token,self.uid,version=after['version'],delete=True)
        with self.factory() as s:
            self.assertIsNone(s.get(WhatsAppChannel,self.uid))
            actions=set(s.scalars(select(PlatformEvent.action).where(PlatformEvent.entity_id==self.uid)))
            self.assertEqual(actions,{'channel_created','channel_draft_edited','channel_draft_deleted'})

    def test_permissions_and_version(self):
        from services.auth.authorization_service import AccessDenied
        from services.postgres.admin.platform_salons import LifecycleConflict
        row=self.listed()
        with self.assertRaises(AccessDenied):
            self.channels.change_draft(self.owner_token,self.uid,version=row['version'],delete=True)
        with self.assertRaises(LifecycleConflict) as cm:
            self.channels.change_draft(self.super_token,self.uid,version='stale',delete=True)
        self.assertEqual(cm.exception.code,'channel_changed')
        with self.assertRaises(LifecycleConflict) as cm:
            self.channels.change_draft(self.super_token,self.uid,version=row['version'],delete=True,runtime_allowed=True)
        self.assertEqual(cm.exception.code,'draft_runtime_allowed')

    def test_previously_activated_cannot_be_deleted(self):
        from models import WhatsAppChannel
        from models.platform_event import PlatformEvent
        from services.postgres.admin.platform_salons import LifecycleConflict
        from services.auth.authorization_service import AuthorizationService
        with self.factory.begin() as s:
            actor=AuthorizationService(s,self.super_token).require_superadmin()
            s.add(PlatformEvent(actor_id=actor.user_id,entity_type='channel',entity_id=self.uid,action='channel_activated'))
        row=self.listed()
        self.assertFalse(row['draft_editable'])
        with self.assertRaises(LifecycleConflict) as cm:
            self.channels.change_draft(self.super_token,self.uid,version=row['version'],delete=True)
        self.assertEqual(cm.exception.code,'draft_has_history')
        with self.factory() as s:
            self.assertIsNotNone(s.get(WhatsAppChannel,self.uid))

    def test_historical_assignment_cannot_be_deleted(self):
        from models import SalonChannel
        from services.postgres.admin.platform_salons import LifecycleConflict
        with self.factory.begin() as s:
            s.add(SalonChannel(channel_id=self.uid,salon_id=self.s1,channel_type='shared',is_active=False))
        row=self.listed()
        self.assertFalse(row['draft_editable'])
        with self.assertRaises(LifecycleConflict):
            self.channels.change_draft(self.super_token,self.uid,version=row['version'],delete=True)
