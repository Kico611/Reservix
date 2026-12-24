import unittest
from messages.service_style import service_description, service_icon


class TestServiceStyle(unittest.TestCase):
    def test_icons(self):
        for name, icon in [('Šišanje', '✂️'), ('Šišanje i brada', '💈'), ('Uređivanje brade', '🪒'), ('Gel nokti', '💅'), ('Pedikura', '🦶'), ('Feniranje', '💨'), ('Bojanje kose', '🎨'), ('Masaža', '✨')]:
            with self.subTest(name=name):
                self.assertEqual(service_icon(name), icon)

    def test_description_and_fallback(self):
        self.assertEqual(service_description('Šišanje', 'Klasično  šišanje'), '✂️ Klasično šišanje')
        self.assertEqual(service_description('Masaža'), '✨ Odaberite ovu uslugu')

    def test_utf16_budget(self):
        result = service_description('Gel nokti', '💅' * 100)
        self.assertLessEqual(len(result.encode('utf-16-le')) // 2, 72)
        self.assertTrue(result.endswith('…'))
