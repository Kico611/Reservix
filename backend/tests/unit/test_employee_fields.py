import unittest
from services.postgres.admin.employee_service import employee_fields

class TestEmployeeFields(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(employee_fields('  Marko  ','  +387 63 123 456 '),('Marko','+387 63 123 456'))
        self.assertEqual(employee_fields('Ivan',' '),('Ivan',None))
    def test_invalid(self):
        for name,phone in [('',None),('A'*151,None),('A\x00B',None),('A','hello'),('A','+'*31),('A','+')]:
            with self.subTest(name=name,phone=phone),self.assertRaises(ValueError):employee_fields(name,phone)
