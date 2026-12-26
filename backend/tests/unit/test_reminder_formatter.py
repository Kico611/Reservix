import unittest
from datetime import datetime, timezone
from messages.reminder_formatter import format_reminder


class TestReminderFormatter(unittest.TestCase):
    def format(self, **changes):
        params = dict(salon_name='Barber Studio', service_name='Šišanje', employee_name='Marko',
                      starts_at=datetime(2027, 1, 18, 14, 30, tzinfo=timezone.utc),
                      timezone_name='Europe/Sarajevo')
        return format_reminder(**(params | changes))

    def test_local_time_and_date(self):
        text = self.format()
        self.assertIn('*15:30*', text)
        self.assertIn('*Ponedjeljak, 18. siječnja 2027.*', text)
        self.assertIn('*Otkaži*', text)
        self.assertNotIn('sutra', text.casefold())

    def test_names(self):
        text = self.format(salon_name='*Barber*\nStudio')
        self.assertIn('*Barber Studio*', text)
        self.assertIn('*Šišanje*', text)
        self.assertIn('*Marko*', text)

    def test_naive_rejected(self):
        with self.assertRaises(ValueError):
            self.format(starts_at=datetime(2027, 1, 18, 14))

    def test_dst_fold(self):
        a = self.format(starts_at=datetime(2027, 10, 31, 0, 30, tzinfo=timezone.utc))
        b = self.format(starts_at=datetime(2027, 10, 31, 1, 30, tzinfo=timezone.utc))
        self.assertIn('02:30 UTC+0200', a)
        self.assertIn('02:30 UTC+0100', b)
