import os
import unittest
from uuid import uuid4, UUID
from test_postgres_workspaces import TestPostgresWorkspaces as _Fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformAccounts(unittest.TestCase):
    setUp = _Fixture.setUp

    def test_directory_permissions_and_no_secrets(self):
        from services.postgres.admin.platform_accounts import PlatformAccountService
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        service = PlatformAccountService(self.factory)
        for token in (self.owner_token, self.worker_token, self.empty_token):
            with self.assertRaises(AccessDenied):
                service.list_all(token)
        with self.assertRaises(AuthenticationRequired):
            service.list_all(None)
        rows = service.list_all(self.super_token)['accounts']
        row = next(r for r in rows if r['id'] == str(self.mixed))
        self.assertEqual({m['role'] for m in row['memberships']}, {'owner', 'employee'})
        for r in rows:
            self.assertNotIn('password_hash', r)
            self.assertNotIn('setup_token', r)
            self.assertNotIn('token_digest', r)

    def test_create_and_reset_reuse_existing_account_service(self):
        from services.auth.account_service import AuthAccountService
        from services.postgres.admin.platform_accounts import PlatformAccountService
        from services.auth.authorization_service import AccessDenied
        auth = AuthAccountService(self.factory)
        args = dict(email=uuid4().hex+'@example.com', full_name='New Owner', role='owner', tenant_id=self.a)
        with self.assertRaises(AccessDenied):
            auth.create_account(self.owner_token, **args)
        issued = auth.create_account(self.super_token, **args)
        uid = UUID(issued['user_id'])
        row = next(r for r in PlatformAccountService(self.factory).list_all(self.super_token)['accounts'] if r['id']==str(uid))
        self.assertTrue(row['setup_pending'])
        self.assertFalse(row['password_set'])
        self.assertEqual(row['memberships'][0]['tenant_id'], str(self.a))
        reset = auth.reset_password(self.super_token, user_id=uid)
        self.assertNotEqual(reset['setup_token'], issued['setup_token'])

    def test_status_revokes_sessions_and_preserves_memberships(self):
        from sqlalchemy import select
        from models import AuthSession, Membership, Salon
        from models.platform_event import PlatformEvent
        from services.postgres.admin.platform_accounts import PlatformAccountService
        from services.postgres.admin.platform_salons import PlatformConflict
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        service = PlatformAccountService(self.factory)
        original = next(r for r in service.list_all(self.super_token)['accounts'] if r['id']==str(self.mixed))
        body = dict(status='inactive', version=original['version'])
        with self.assertRaises(AccessDenied):
            service.set_status(self.owner_token, self.mixed, body)
        changed = service.set_status(self.super_token, self.mixed, body)
        self.assertFalse(changed['is_active'])
        with self.assertRaises(AuthenticationRequired):
            self.service.list_workspaces(self.mixed_token)
        with self.assertRaises(PlatformConflict):
            service.set_status(self.super_token, self.mixed, body)
        with self.factory() as s:
            self.assertIsNone(s.scalar(select(AuthSession.user_id).where(AuthSession.user_id==self.mixed)))
            self.assertEqual(len(list(s.scalars(select(Membership).where(Membership.user_id==self.mixed)))), 2)
            self.assertTrue(s.get(Salon,self.s1).is_active)
            self.assertIsNotNone(s.scalar(select(PlatformEvent.id).where(PlatformEvent.entity_id==self.mixed,PlatformEvent.action=='account_deactivated')))
        activated = service.set_status(self.super_token, self.mixed, dict(status='active',version=changed['version']))
        self.assertTrue(activated['is_active'])
        with self.assertRaises(AuthenticationRequired):
            self.service.list_workspaces(self.mixed_token)

    def test_superadmin_is_protected(self):
        from services.auth.authorization_service import AccessDenied, AuthorizationService
        from services.postgres.admin.platform_accounts import PlatformAccountService
        service = PlatformAccountService(self.factory)
        with self.factory() as s:
            uid = AuthorizationService(s,self.super_token).require_superadmin().user_id
        row = next(r for r in service.list_all(self.super_token)['accounts'] if r['id']==str(uid))
        with self.assertRaises(AccessDenied):
            service.set_status(self.super_token,uid,dict(status='inactive',version=row['version']))


del _Fixture
