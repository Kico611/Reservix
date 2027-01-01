import unittest
from services.postgres.admin.platform_salons import clean_salon, region


class TestPlatformSalonPolicy(unittest.TestCase):
    def test_valid_text_and_country(self):
        self.assertEqual(clean_salon({'name': ' Barber  Studio ', 'city': 'Mostar', 'address': ''}),
                         {'name': 'Barber Studio', 'city': 'Mostar', 'address': None})
        self.assertEqual(region('BA')['currency'], 'BAM')
        self.assertEqual(region('HR')['timezone'], 'Europe/Zagreb')

    def test_invalid_data(self):
        for data in ({'name': '', 'city': 'Mostar'}, {'name': 'Salon', 'city': 'x'*101}, {'name': 'a\x00b', 'city': 'Mostar'}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                clean_salon(data)

    def test_unsupported_country(self):
        with self.assertRaises(ValueError):
            region('US')
