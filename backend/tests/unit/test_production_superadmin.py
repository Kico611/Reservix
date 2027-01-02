"""Isolated SQLite transaction tests; never connect to real production."""
import os
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from models import User, Membership, AuthSession, PasswordSetup, PlatformEvent
from repositories.postgres.user_repository import UserRepository
from services.auth.passwords import hash_password, verify_password
from services.auth.production_superadmin import _apply, _require_explicit_production, Refused


class TestProductionSuperadmin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_hash = hash_password('synthetic old password!')
        cls.new_hash = hash_password('synthetic new password!')

    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        self.addCleanup(self.engine.dispose)
        # PostgreSQL btrim() is used in the real User CHECK constraint.
        @event.listens_for(self.engine, 'connect')
        def sqlite_functions(connection, _record):
            connection.create_function('btrim', 1, lambda value: value.strip(' ') if value is not None else None, deterministic=True)
        # Only these tables are used; no external DB or tenant creation.
        for model in (User, Membership, AuthSession, PasswordSetup, PlatformEvent):
            model.__table__.create(self.engine)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False, autoflush=False)
        self.email = 'operator@example.com'

    def apply(self, action, email=None, hashed=None):
        with self.factory.begin() as session:
            return _apply(session, action, email, hashed)

    def create(self):
        self.apply('create', self.email, self.old_hash)
        with self.factory() as session:
            return UserRepository(session).get_by_email(self.email).id

    def add_credentials(self, uid):
        now = datetime.now(timezone.utc)
        with self.factory.begin() as session:
            session.add(AuthSession(user_id=uid, token_digest=uuid4().hex + uuid4().hex,
                                    created_at=now, expires_at=now+timedelta(hours=1)))
            session.add(PasswordSetup(user_id=uid, token_digest=uuid4().hex + uuid4().hex,
                                      created_at=now, expires_at=now+timedelta(hours=1)))

    def test_explicit_production_guard(self):
        for env in ({}, {'RESERVIX_ENV':'development'}, {'RESERVIX_ENV':'production','RUN_POSTGRES_TESTS':'1'}):
            with patch.dict(os.environ, env, clear=True), self.assertRaises(Refused):
                _require_explicit_production()
        with patch.dict(os.environ, {'RESERVIX_ENV':'production'}, clear=True):
            _require_explicit_production()

    def test_create_once_and_audit(self):
        self.assertIn('accounts: 0', self.apply('status'))
        uid = self.create()
        with self.assertRaises(Refused):
            self.apply('create', 'second@example.com', self.new_hash)
        with self.factory() as session:
            user = session.get(User, uid)
            self.assertTrue(user.is_super_admin and user.is_active)
            self.assertTrue(verify_password('synthetic old password!', user.password_hash))
            self.assertEqual(session.scalar(select(PlatformEvent.action)), 'cli_superadmin_created')
        self.assertIn('accounts: 1', self.apply('status'))

    def test_no_promotion_or_normal_account_recovery(self):
        with self.factory.begin() as session:
            user = UserRepository(session).create(email=self.email)
            uid = user.id
            user.password_hash = self.old_hash
        for action in ('create', 'reset-password', 'revoke-sessions'):
            with self.assertRaises(Refused):
                self.apply(action, self.email, self.new_hash)
        with self.factory() as session:
            user = session.get(User, uid)
            self.assertFalse(user.is_super_admin)
            self.assertEqual(user.password_hash, self.old_hash)
            self.assertIsNone(session.scalar(select(PlatformEvent.id)))

    def test_reset_atomic_revocation_and_audit(self):
        uid = self.create()
        self.add_credentials(uid)
        self.apply('reset-password', self.email, self.new_hash)
        with self.factory() as session:
            user = session.get(User, uid)
            self.assertFalse(verify_password('synthetic old password!', user.password_hash))
            self.assertTrue(verify_password('synthetic new password!', user.password_hash))
            self.assertIsNone(session.scalar(select(AuthSession.token_digest)))
            self.assertIsNone(session.get(PasswordSetup, uid))
            self.assertIn('cli_superadmin_password_reset', list(session.scalars(select(PlatformEvent.action))))

    def test_revoke_does_not_change_password(self):
        uid = self.create()
        self.add_credentials(uid)
        self.apply('revoke-sessions', self.email)
        with self.factory() as session:
            self.assertEqual(session.get(User, uid).password_hash, self.old_hash)
            self.assertIsNone(session.scalar(select(AuthSession.token_digest)))
            self.assertIsNone(session.get(PasswordSetup, uid))
            self.assertIn('cli_superadmin_sessions_revoked', list(session.scalars(select(PlatformEvent.action))))

    def test_inactive_admin_cannot_be_reactivated_or_replaced(self):
        uid = self.create()
        with self.factory.begin() as session:
            session.get(User, uid).is_active = False
        for action in ('create', 'reset-password', 'revoke-sessions'):
            with self.assertRaises(Refused):
                self.apply(action, self.email, self.new_hash)
        with self.factory() as session:
            self.assertFalse(session.get(User, uid).is_active)
            self.assertEqual(session.get(User, uid).password_hash, self.old_hash)

    def test_rollback_if_audit_fails(self):
        uid = self.create()
        self.add_credentials(uid)
        with self.assertRaises(RuntimeError):
            with self.factory.begin() as session:
                _apply(session, 'reset-password', self.email, self.new_hash)
                raise RuntimeError('synthetic transaction failure')
        with self.factory() as session:
            self.assertEqual(session.get(User, uid).password_hash, self.old_hash)
            self.assertIsNotNone(session.scalar(select(AuthSession.token_digest)))
            self.assertIsNotNone(session.get(PasswordSetup, uid))
            self.assertEqual(list(session.scalars(select(PlatformEvent.action))), ['cli_superadmin_created'])

    def test_tenant_membership_blocks_recovery(self):
        uid = self.create()
        with self.factory.begin() as session:
            session.add(Membership(user_id=uid, tenant_id=uuid4(), role='owner'))
        for action in ('reset-password', 'revoke-sessions'):
            with self.assertRaises(Refused):
                self.apply(action, self.email, self.new_hash)
        with self.factory() as session:
            self.assertEqual(session.get(User, uid).password_hash, self.old_hash)
