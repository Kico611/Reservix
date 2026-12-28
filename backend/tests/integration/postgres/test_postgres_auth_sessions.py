import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestPostgresAuthSessions(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import delete, text
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from models import RateLimitBucket
        from repositories.postgres.user_repository import UserRepository
        from services.auth.passwords import hash_password
        from services.auth.session_service import AuthSessionService
        self.assertIn(engine.url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertEqual(engine.url.database, "reservix_dev")
        conn = engine.connect()
        self.addCleanup(conn.close)
        tx = conn.begin()
        self.addCleanup(tx.rollback)
        self.assertEqual(conn.scalar(text("SELECT current_database()")), "reservix_dev")
        self.factory = sessionmaker(bind=conn, autoflush=False, expire_on_commit=False,
                                    join_transaction_mode="create_savepoint")
        self.email = uuid4().hex + "@example.com"
        self.password = "synthetic local password 123!"
        with self.factory.begin() as session:
            # Rollback restores preexisting global budget. Never commit fixtures.
            session.execute(delete(RateLimitBucket).where(RateLimitBucket.scope == "auth_login_global"))
            user = UserRepository(session).create(email=self.email)
            user.password_hash = hash_password(self.password)
            self.user_id = user.id
        self.service = AuthSessionService(self.factory)

    def test_login_digest_logout_and_expiry(self):
        from sqlalchemy import select
        from models import AuthSession
        from services.auth.session_policy import token_digest
        token, profile = self.service.login(self.email.upper(), self.password)
        self.assertEqual(profile["id"], str(self.user_id))
        self.assertNotIn("password_hash", profile)
        with self.factory.begin() as session:
            row = session.get(AuthSession, token_digest(token))
            self.assertIsNotNone(row)
            self.assertNotEqual(row.token_digest, token)
        self.assertEqual(self.service.current_user(token)["id"], str(self.user_id))
        self.service.logout(token)
        self.assertIsNone(self.service.current_user(token))
        token, _ = self.service.login(self.email, self.password)
        with self.factory.begin() as session:
            row = session.get(AuthSession, token_digest(token))
            row.created_at -= timedelta(days=2)
            row.expires_at -= timedelta(days=2)
        self.assertIsNone(self.service.current_user(token))

    def test_remembered_session_and_superadmin_cap(self):
        from models import AuthSession, User
        from services.auth.session_policy import token_digest
        ordinary, _ = self.service.login(self.email, self.password)
        remembered, _ = self.service.login(self.email, self.password, remember_me=True)
        with self.factory.begin() as session:
            normal = session.get(AuthSession, token_digest(ordinary))
            long = session.get(AuthSession, token_digest(remembered))
            self.assertEqual(normal.expires_at - normal.created_at, timedelta(hours=12))
            self.assertEqual(long.expires_at - long.created_at, timedelta(days=30))
            long.created_at -= timedelta(days=1)
            long.expires_at -= timedelta(days=1)
        self.assertIsNotNone(self.service.current_user(remembered))
        with self.factory.begin() as session:
            session.get(User, self.user_id).is_super_admin = True
        self.assertIsNone(self.service.current_user(remembered))
        token, _ = self.service.login(self.email, self.password, remember_me=True)
        with self.factory() as session:
            row = session.get(AuthSession, token_digest(token))
            self.assertEqual(row.expires_at - row.created_at, timedelta(hours=12))
        self.service.logout(token)
        self.assertIsNone(self.service.current_user(token))

    def test_disabled_account_and_revocation(self):
        from repositories.postgres.user_repository import UserRepository
        from services.auth.session_service import LoginRejected
        token, _ = self.service.login(self.email, self.password)
        with self.factory.begin() as session:
            UserRepository(session).set_active(self.user_id, False)
        self.assertIsNone(self.service.current_user(token))
        with self.assertRaises(LoginRejected):
            self.service.login(self.email, self.password)
        with self.factory.begin() as session:
            UserRepository(session).set_active(self.user_id, True)
        self.assertIsNone(self.service.current_user(token))

    def test_failed_login_is_durable_and_limited(self):
        from sqlalchemy import select
        from models import AuthSession, RateLimitBucket
        from services.auth.session_policy import login_quotas
        from services.auth.session_service import LoginRejected, LoginLimited
        # Avoid minute-boundary flakiness: assert each committed attempt exists;
        # saturate the CURRENT window explicitly for the final check.
        for _ in range(2):
            with self.assertRaises(LoginRejected):
                self.service.login(self.email, "incorrect password")
        quota = login_quotas(self.email)[1]
        with self.factory.begin() as session:
            from sqlalchemy import func
            from core.rate_limit_policy import minute_window
            row = session.get(RateLimitBucket, (quota.scope, quota.subject))
            self.assertIsNotNone(row)
            self.assertGreaterEqual(row.used, 1)
            row.window_start = minute_window(session.scalar(select(func.clock_timestamp())))[0]
            row.used = quota.limit
            self.assertIsNone(session.scalar(select(AuthSession).where(AuthSession.user_id == self.user_id)))
        try:
            self.service.login(self.email, "incorrect password")
        except LoginLimited as exc:
            self.assertGreater(exc.retry_after, 0)
        except LoginRejected:
            # A UTC-minute rollover legitimately resets a fixed-window quota.
            with self.factory() as session:
                current = session.get(RateLimitBucket, (quota.scope, quota.subject))
                self.assertEqual(current.used, 1)
        else:
            self.fail("Incorrect password accepted")
