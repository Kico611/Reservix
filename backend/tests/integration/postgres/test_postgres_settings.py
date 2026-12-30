import unittest
from test_postgres_dashboard import TestPostgresDashboard as _DashboardFixture
from services.postgres.admin.settings_service import SettingsService,SettingsConflict
from services.auth.authorization_service import AccessDenied,AuthenticationRequired

@unittest.skipUnless(__import__('os').getenv('RUN_POSTGRES_TESTS')=='1','PostgreSQL tests disabled')
class TestPostgresSettings(unittest.TestCase):
    setUp=_DashboardFixture.setUp
    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()
    def test_defaults_and_save(self):
        svc=SettingsService(self.factory);r=svc.get(self.owner_token,self.a,self.s1)
        self.assertFalse(r['reminder_enabled']);self.assertEqual(r['lead_minutes'],1440)
        data=dict(name='Updated',city='Mostar',address='Test 1',reminder_enabled='yes',lead_minutes='120',version=r['version'])
        updated=svc.update(self.owner_token,self.a,self.s1,data)
        self.assertEqual(updated['name'],'Updated');self.assertTrue(updated['reminder_enabled']);self.assertEqual(updated['lead_minutes'],120)
        self.assertEqual(svc.get(self.owner_token,self.a,self.s1),updated)
        self.assertEqual(self.service.overview(self.owner_token,self.a,self.s1)['counts']['confirmed'],2)
        with self.assertRaises(SettingsConflict):svc.update(self.owner_token,self.a,self.s1,data)
    def test_scope(self):
        svc=SettingsService(self.factory)
        for token,tid,sid in [(self.owner_token,self.b,self.s2),(self.worker_token,self.a,self.s1)]:
            with self.assertRaises(AccessDenied):svc.get(token,tid,sid)
        with self.assertRaises(AuthenticationRequired):svc.get(None,self.a,self.s1)
    def test_currency_requires_safe_catalog_and_preserves_history(self):
        from models import Appointment, Service, EmployeeService
        from sqlalchemy import select
        from services.postgres.admin.settings_service import CurrencyConflict
        svc=SettingsService(self.factory)
        scope=(self.owner_token,self.a,self.s1)
        initial=svc.get(*scope)
        body=dict(name=initial['name'],city=initial['city'],address=initial['address'],
                  reminder_enabled='no',lead_minutes='1440',version=initial['version'],currency='EUR')
        with self.assertRaises(CurrencyConflict):svc.update(*scope,body)
        with self.factory.begin() as session:
            for row in session.scalars(select(Service).where(Service.salon_id==self.s1)):row.price=None
            for row in session.scalars(select(EmployeeService).where(EmployeeService.salon_id==self.s1)):row.custom_price=None
            for row in session.scalars(select(Appointment).where(Appointment.salon_id==self.s1)):row.status='completed'
        changed=svc.update(*scope,body)
        self.assertEqual(changed['currency'],'EUR')
        with self.factory() as session:
            self.assertEqual({a.currency for a in session.scalars(select(Appointment).where(Appointment.salon_id==self.s1))},{'BAM'})
        from services.postgres.admin.service_admin import ServiceAdminService, ServiceConflict
        catalog=ServiceAdminService(self.factory)
        fields=dict(name='Euro test',description=None,duration_minutes=30,price='12.50',active=True,assignments=[])
        with self.assertRaises(ServiceConflict):catalog.save(*scope,None,{**fields,'currency':'BAM'})
        catalog.save(*scope,None,{**fields,'currency':'EUR'})
        self.assertEqual(catalog.list(*scope)['currency'],'EUR')

del _DashboardFixture
