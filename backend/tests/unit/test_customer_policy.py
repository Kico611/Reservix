import unittest
from services.postgres.admin.customer_policy import customer_name, search_text, page_offset

class TestCustomerPolicy(unittest.TestCase):
    def test_name_normalization(self):
        self.assertEqual(customer_name('  Željko   Marić '), 'Željko Marić')
    def test_invalid_name(self):
        for value in ('', '  ', 'a'*151, 'a\x00b', '\ud800', None):
            with self.subTest(value=repr(value)), self.assertRaises(ValueError):
                customer_name(value)
    def test_search(self):
        self.assertEqual(search_text('  387%_  '), '387%_')
        for value in ('a'*151, '\x00', '\udfff', None):
            with self.assertRaises(ValueError):search_text(value)
    def test_pages(self):
        self.assertEqual(page_offset(1),0);self.assertEqual(page_offset(2),25)
        for page in (0,-1,10001,True,1.5,'1'):
            with self.assertRaises(ValueError):page_offset(page)
