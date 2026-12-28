import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresAuthAccounts(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text, select, func, delete
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from models import AuthSession, RateLimitBucket
        from repositories.postgres import TenantRepository, SalonRepository, EmployeeRepository, UserRepository
        from services.auth.session_policy import issue_token, token_digest
        from services.auth.session_service import AuthSessionService, DUMMY_HASH
        from services.auth.account_service import AuthAccountService
        self.assertIn(engine.url.host, ('localhost', '127.0.0.1', '::1'))
        self.assertEqual(engine.url.database, 'reservix_dev')
        conn = engine.connect()
        self.addCleanup(conn.close)
        tx = conn.begin()
        self.addCleanup(tx.rollback)
        self.assertEqual(conn.scalar(text('SELECT current_database()')), 'reservix_dev')
        self.factory = sessionmaker(bind=conn, autoflush=False, expire_on_commit=False,
                                    join_transaction_mode='create_savepoint')
        with self.factory.begin() as s:
            s.execute(delete(RateLimitBucket).where(RateLimitBucket.scope == 'auth_login_global'))
            tenants, salons, employees, users = TenantRepository(s), SalonRepository(s), EmployeeRepository(s), UserRepository(s)
            self.tenant = tenants.create(name='Account A').id
            self.other = tenants.create(name='Account B').id
            self.salon = salons.create(tenant_id=self.tenant, name='Account A', city='Mostar', country='BA',
                                       currency='BAM', timezone='Europe/Sarajevo').id
            self.foreign = salons.create(tenant_id=self.other, name='Account B', city='Mostar', country='BA',
                                         currency='BAM', timezone='Europe/Sarajevo').id
            self.worker = employees.create(tenant_id=self.tenant, salon_id=self.salon, name='Worker').id
            self.foreign_worker = employees.create(tenant_id=self.other, salon_id=self.foreign, name='Foreign').id
            def actor(superadmin=False):
                u = users.create(email=uuid4().hex+'@example.com')
                u.password_hash = DUMMY_HASH
                u.is_super_admin = superadmin
                token = issue_token()
                now = s.scalar(select(func.clock_timestamp()))
                s.add(AuthSession(token_digest=token_digest(token), user_id=u.id, created_at=now,
                                  expires_at=now+timedelta(hours=12)))
                s.flush()
                return u.id, token
            self.super_id, self.super_token = actor(True)
            self.owner_id, self.owner_token = actor()
            self.other_owner, self.other_token = actor()
            users.assign_membership(user_id=self.owner_id, tenant_id=self.tenant, role='owner')
            users.assign_membership(user_id=self.other_owner, tenant_id=self.other, role='owner')
        self.accounts = AuthAccountService(self.factory)
        self.sessions = AuthSessionService(self.factory)
        self.email = uuid4().hex+'@example.com'
        self.password = 'synthetic first password 123!'
        self.new_password = 'synthetic second password 456!'

    def create_worker(self):
        return self.accounts.create_account(self.owner_token, email=self.email, full_name='Test worker',
            role='employee', tenant_id=self.tenant, salon_id=self.salon, employee_id=self.worker)

    def test_create_redeem_change_and_revoke(self):
        from uuid import UUID
        from sqlalchemy import select
        from models import User, PasswordSetup, AuthAccountEvent
        from services.auth.session_policy import token_digest
        from services.auth.account_service import InvalidSetup
        result = self.create_worker()
        uid = UUID(result['user_id'])
        with self.factory() as s:
            self.assertIsNone(s.get(User, uid).password_hash)
            self.assertEqual(s.get(PasswordSetup, uid).token_digest, token_digest(result['setup_token']))
        self.accounts.complete_setup(result['setup_token'], self.password)
        with self.assertRaises(InvalidSetup):
            self.accounts.complete_setup(result['setup_token'], self.password)
        token, profile = self.sessions.login(self.email, self.password, remember_me=True)
        self.assertEqual(profile['memberships'][0]['employee_id'], str(self.worker))
        self.accounts.change_password(token, self.password, self.new_password)
        self.assertIsNone(self.sessions.current_user(token))
        # Five attempts per email/minute are already possible in this flow;
        # clear test-local buckets before the last independent login assertion.
        from models import RateLimitBucket
        from services.auth.session_policy import login_quotas
        with self.factory.begin() as s:
            q = login_quotas(self.email)[1]
            row = s.get(RateLimitBucket, (q.scope, q.subject))
            if row: s.delete(row)
        token, _ = self.sessions.login(self.email, self.new_password)
        self.accounts.revoke_all(token)
        self.assertIsNone(self.sessions.current_user(token))
        with self.factory() as s:
            self.assertIsNone(s.get(PasswordSetup, uid))
            actions = set(s.scalars(select(AuthAccountEvent.action).where(AuthAccountEvent.target_id == uid)))
            self.assertEqual(actions, {'account_created', 'password_set', 'password_changed', 'sessions_revoked'})

    def test_permissions_duplicate_and_cross_tenant(self):
        from services.auth.authorization_service import AccessDenied
        from services.auth.account_service import AccountConflict
        self.create_worker()
        with self.assertRaises(AccountConflict):
            self.create_worker()
        with self.assertRaises(AccessDenied):
            self.accounts.create_account(self.owner_token, email=uuid4().hex+'@example.com', full_name=None,
                role='owner', tenant_id=self.tenant)
        with self.assertRaises(AccessDenied):
            self.accounts.create_account(self.owner_token, email=uuid4().hex+'@example.com', full_name=None,
                role='employee', tenant_id=self.other, salon_id=self.foreign, employee_id=self.foreign_worker)
        owner = self.accounts.create_account(self.super_token, email=uuid4().hex+'@example.com', full_name='Owner',
            role='owner', tenant_id=self.other)
        self.assertIn('setup_token', owner)

    def test_reset_rotates_revokes_and_rejects_shared_identity(self):
        from uuid import UUID
        from repositories.postgres.user_repository import UserRepository
        from services.auth.authorization_service import AccessDenied
        from services.auth.account_service import InvalidSetup
        result = self.create_worker()
        uid = UUID(result['user_id'])
        self.accounts.complete_setup(result['setup_token'], self.password)
        token, _ = self.sessions.login(self.email, self.password)
        with self.assertRaises(AccessDenied):
            self.accounts.reset_password(self.other_token, user_id=uid, tenant_id=self.other)
        with self.assertRaises(AccessDenied):
            self.accounts.reset_password(self.owner_token, user_id=self.super_id, tenant_id=self.tenant)
        first = self.accounts.reset_password(self.owner_token, user_id=uid, tenant_id=self.tenant)
        self.assertIsNone(self.sessions.current_user(token))
        second = self.accounts.reset_password(self.owner_token, user_id=uid, tenant_id=self.tenant)
        self.assertNotEqual(first['setup_token'], second['setup_token'])
        with self.assertRaises(InvalidSetup):
            self.accounts.complete_setup(first['setup_token'], self.new_password)
        self.accounts.complete_setup(second['setup_token'], self.new_password)
        with self.factory.begin() as s:
            repo = UserRepository(s)
            repo.assign_membership(user_id=uid, tenant_id=self.other, role='employee',
                                   salon_id=self.foreign, employee_id=self.foreign_worker)
            repo.set_membership_active(uid, self.other, self.foreign, is_active=False)
        with self.assertRaises(AccessDenied):
            self.accounts.reset_password(self.owner_token, user_id=uid, tenant_id=self.tenant)
        self.accounts.reset_password(self.super_token, user_id=uid)

    def test_expiry_and_deactivation(self):
        from uuid import UUID
        from models import PasswordSetup
        from repositories.postgres.user_repository import UserRepository
        from services.auth.account_service import InvalidSetup
        result = self.create_worker()
        uid = UUID(result['user_id'])
        with self.factory.begin() as s:
            setup = s.get(PasswordSetup, uid)
            setup.created_at -= timedelta(days=2)
            setup.expires_at -= timedelta(days=2)
        with self.assertRaises(InvalidSetup):
            self.accounts.complete_setup(result['setup_token'], self.password)
        result = self.accounts.reset_password(self.owner_token, user_id=uid, tenant_id=self.tenant)
        with self.factory.begin() as s:
            repo = UserRepository(s)
            repo.set_active(uid, False)
            repo.set_active(uid, True)
            self.assertIsNone(s.get(PasswordSetup, uid))
        with self.assertRaises(InvalidSetup):
            self.accounts.complete_setup(result['setup_token'], self.password)
