import unittest
from services.auth.identifiers import normalize_email
from services.auth.passwords import hash_password, verify_password, needs_rehash


class TestLocalAuthFoundation(unittest.TestCase):
    def test_email_normalization(self):
        self.assertEqual(normalize_email("  Owner@Example.COM  "), "owner@example.com")

    def test_bad_email(self):
        for value in (None, "", "bad", "a@b", "a b@example.com", "a\x00@example.com", "a@@example.com"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_email(value)

    def test_password_hash(self):
        password = "long synthetic password 123!"
        a, b = hash_password(password), hash_password(password)
        self.assertTrue(a.startswith("$argon2id$"))
        self.assertNotEqual(a, b)
        self.assertTrue(verify_password(password, a))
        self.assertFalse(verify_password(password + "x", a))
        self.assertFalse(needs_rehash(a))

    def test_password_bounds(self):
        for value in (None, "short", "abcd!", "abcdef", "123456", "abcde ", "x" * 1024 + "!", "\ud800" * 15):
            with self.subTest(value=value), self.assertRaises(ValueError):
                hash_password(value)

    def test_no_credential_or_malformed_hash(self):
        for value in (None, "not-a-hash", "$argon2id$invalid"):
            self.assertFalse(verify_password("long synthetic password", value))

    def test_password_is_not_trimmed(self):
        password = " synthetic password 123! "
        stored = hash_password(password)
        self.assertTrue(verify_password(password, stored))
        self.assertFalse(verify_password(password.strip(), stored))

    def test_new_password_policy(self):
        for password in ("abcde!", "12345@", "čćžšđ#", "😀😀😀😀😀!"):
            with self.subTest(password=password):
                self.assertTrue(verify_password(password, hash_password(password)))

    def test_existing_hash_still_verifies(self):
        from argon2 import PasswordHasher
        old_password = "old password without punctuation"
        stored = PasswordHasher().hash(old_password)
        self.assertTrue(verify_password(old_password, stored))
