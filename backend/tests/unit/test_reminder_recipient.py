import unittest
from services.postgres.messaging.reminder_recipient import resolve_recipient


class TestReminderRecipient(unittest.TestCase):
    def test_phone(self):
        self.assertEqual(resolve_recipient([('phone', '+38763123456')]), ('phone', '+38763123456'))

    def test_lid(self):
        self.assertEqual(resolve_recipient([('lid', '123456789')]), ('lid', '123456789'))

    def test_ambiguous(self):
        self.assertIsNone(resolve_recipient([('phone', '+38763123456'), ('lid', '123456789')]))
        self.assertIsNone(resolve_recipient([('phone', '+38763123456'), ('phone', '+38763123457')]))

    def test_invalid_or_unsupported(self):
        for rows in ([], [('phone', '063123456')], [('bsuid', '123')], [('lid', 'abc')]):
            with self.subTest(rows=rows):
                self.assertIsNone(resolve_recipient(rows))
