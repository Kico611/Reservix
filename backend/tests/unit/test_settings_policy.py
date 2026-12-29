import unittest
from services.postgres.admin.settings_policy import clean_settings
class TestSettingsPolicy(unittest.TestCase):
    def data(self,**extra):return dict(name=' Salon ',city='Mostar',address='',reminder_enabled='no',lead_minutes='1440',**{})|extra
    def test_valid(self):
        self.assertEqual(clean_settings(self.data()),dict(name='Salon',city='Mostar',address=None,enabled=False,lead_minutes=1440))
    def test_invalid(self):
        for extra in [dict(name=' '),dict(name='x\x00'),dict(city='x'*101),dict(lead_minutes='59'),dict(lead_minutes='10081'),dict(lead_minutes='NaN'),dict(reminder_enabled='true')]:
            with self.subTest(extra=extra),self.assertRaises(ValueError):clean_settings(self.data(**extra))
    def test_bounds(self):
        for n in ('60','10080'):self.assertEqual(clean_settings(self.data(lead_minutes=n,reminder_enabled='yes'))['lead_minutes'],int(n))
