import os
import unittest
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestLocalAccountStorage(unittest.TestCase):
    def test_local_account_credentials_and_uniqueness(self):
        from sqlalchemy import inspect, text
        from sqlalchemy.exc import IntegrityError
        from core.database import SessionLocal, engine
        from models import User
        from repositories.postgres import UserRepository
        from services.auth.passwords import hash_password, verify_password
        self.assertIn(engine.url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertEqual(engine.url.database, "reservix_dev")
        with SessionLocal() as session:
            try:
                self.assertEqual(session.scalar(text("SELECT current_database()")), "reservix_dev")
                columns = {c["name"] for c in inspect(session.connection()).get_columns("users")}
                self.assertNotIn("firebase_uid", columns)
                self.assertIn("password_hash", columns)
                repo = UserRepository(session)
                email = f"{uuid4().hex}@example.com"
                user = repo.create(email=email.upper())
                self.assertEqual(user.email, email)
                self.assertIsNone(user.password_hash)
                self.assertFalse(user.is_super_admin)
                self.assertEqual(repo.get_by_email(" " + email.upper() + " ").id, user.id)
                user.password_hash = hash_password("synthetic credential 123!")
                session.flush()
                session.expire(user)
                self.assertTrue(verify_password("synthetic credential 123!", user.password_hash))
                with self.assertRaises(IntegrityError), session.begin_nested():
                    repo.create(email=email.upper())
                with self.assertRaises(IntegrityError), session.begin_nested():
                    session.add(User(email=None, password_hash=user.password_hash))
                    session.flush()
            finally:
                session.rollback()
