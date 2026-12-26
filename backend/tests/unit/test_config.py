import os
import unittest
from unittest.mock import patch

from core.config import get_database_url


class TestConfig(unittest.TestCase):
    def test_database_url(self):
        url = "postgresql+psycopg://example:example@localhost:5433/reservix_dev"
        with patch.dict(os.environ, {"DATABASE_URL": url}):
            self.assertEqual(get_database_url(), url)

    def test_empty_database_url(self):
        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            with self.assertRaisesRegex(ValueError, "DATABASE_URL is not configured"):
                get_database_url()

    def test_missing_database_url(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "DATABASE_URL is not configured"):
                get_database_url()


if __name__ == "__main__":
    unittest.main()
