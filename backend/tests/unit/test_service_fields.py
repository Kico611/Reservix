import unittest
from decimal import Decimal
from uuid import uuid4
from services.postgres.admin.service_admin import service_fields


def sample():
    return {'name':' Šišanje ', 'description':'', 'duration_minutes':30,'price':'20.50','active':True,'assignments':[]}


class TestServiceFields(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(service_fields(sample()),('Šišanje',None,30,Decimal('20.50'),True,{}))
    def test_inheritance_and_free(self):
        eid=uuid4(); data=sample();data['assignments']=[{'employee_id':str(eid),'custom_duration_minutes':None,'custom_price':'0'}]
        self.assertEqual(service_fields(data)[-1],{eid:(None,Decimal('0'))})
    def test_invalid_fields(self):
        for key, values in {'price':['NaN','1e3','-1','1.234','100000000',3], 'duration_minutes':[0,-1,1441,2.5,True], 'name':['','\x00',None], 'active':['yes',1], 'description':['x'*1001,2]}.items():
            for value in values:
                with self.subTest(key=key,value=value),self.assertRaises(ValueError): service_fields({**sample(),key:value})
    def test_duplicate_assignment_and_unknown_keys(self):
        a={'employee_id':str(uuid4()),'custom_duration_minutes':45,'custom_price':None}
        for data in [{**sample(),'assignments':[a,a]}, {**sample(),'assignments':[dict(a,extra=True)]}, {**sample(),'extra':True}]:
            with self.assertRaises(ValueError):service_fields(data)
    def test_version_required(self):
        with self.assertRaises(ValueError): service_fields(sample(),update=True)
        self.assertEqual(service_fields({**sample(),'version':'2026-12-29T12:00:00+00:00'},update=True)[2],30)
