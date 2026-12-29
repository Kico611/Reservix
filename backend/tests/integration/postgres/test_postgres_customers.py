import os
import unittest
from datetime import timedelta
from uuid import UUID
import test_postgres_dashboard as fixture

@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS')=='1','PostgreSQL tests disabled')
class TestPostgresCustomers(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.customer_admin import CustomerAdminService
        fixture.TestPostgresDashboard.setUp(self)
        self.service=CustomerAdminService(self.factory,clock=lambda:self.now)
        self.scope=(self.owner_token,self.a,self.s1)
        self.customer_id=UUID(self.service.list(*self.scope)['customers'][0]['id'])
    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()
        super().tearDownClass()
    def test_counts_and_history(self):
        from sqlalchemy import select
        from models import Appointment
        with self.factory.begin() as s:
            rows=list(s.scalars(select(Appointment).where(Appointment.customer_id==self.customer_id).order_by(Appointment.id)))
            rows[0].status='completed'; rows[0].starts_at=self.now-timedelta(hours=2);rows[0].ends_at=self.now-timedelta(hours=1)
        result=self.service.detail(*self.scope,self.customer_id)
        c=result['customer']
        self.assertEqual((c['total'],c['completed'],c['upcoming'],c['cancelled'],c['no_show']),(2,1,1,0,0))
        self.assertIsNotNone(c['last_visit']); self.assertIsNotNone(c['next_visit'])
        self.assertEqual(len(result['appointments']),2)
        self.assertEqual(result['appointments'][0]['price'],'20.50')
    def test_search_and_pagination(self):
        from models import Customer
        with self.factory.begin() as s:
            c=s.get(Customer,self.customer_id);c.phone_number='+38761123456'
        self.assertEqual(len(self.service.list(*self.scope,'test CLIENT')['customers']),1)
        self.assertEqual(len(self.service.list(*self.scope,'611234')['customers']),1)
        self.assertEqual(self.service.list(*self.scope,'%')['customers'],[])
        self.assertEqual(self.service.list(*self.scope,'',2)['customers'],[])
    def test_other_salon_and_tenant_excluded(self):
        from sqlalchemy import select
        from models import Customer
        from repositories.postgres import SalonRepository, CustomerRepository
        from services.postgres.admin.customer_admin import CustomerNotFound
        with self.factory.begin() as s:
            second=SalonRepository(s).create(tenant_id=self.a,name='Second',city='Mostar',country='BA',currency='BAM',timezone='Europe/Sarajevo').id
            foreign=s.scalar(select(Customer.id).where(Customer.tenant_id==self.b))
            orphan=CustomerRepository(s).create(tenant_id=self.a,full_name='Orphan').id
        self.assertEqual(self.service.list(self.owner_token,self.a,second)['customers'],[])
        for scope,cid in [(self.scope,foreign),(self.scope,orphan),((self.owner_token,self.a,second),self.customer_id)]:
            with self.assertRaises(CustomerNotFound): self.service.detail(*scope,cid)
            with self.assertRaises(CustomerNotFound): self.service.rename(*scope,cid,{'name':'Changed','version':'wrong'})
    def test_owner_only(self):
        from services.auth.authorization_service import AuthenticationRequired, AccessDenied
        for scope in [(self.worker_token,self.a,self.s1),(self.owner_token,self.b,self.s2)]:
            with self.assertRaises(AccessDenied): self.service.list(*scope)
            with self.assertRaises(AccessDenied): self.service.detail(*scope,self.customer_id)
            with self.assertRaises(AccessDenied): self.service.rename(*scope,self.customer_id,{'name':'Changed','version':'wrong'})
        with self.assertRaises(AuthenticationRequired): self.service.list(None,self.a,self.s1)
    def test_rename_preserves_contact_and_history(self):
        from models import Customer
        from services.postgres.admin.customer_admin import CustomerConflict
        with self.factory.begin() as s: s.get(Customer,self.customer_id).phone_number='+38761123456'
        before=self.service.detail(*self.scope,self.customer_id)
        data={'name':'  Novi   naziv ','version':before['customer']['version']}
        self.service.rename(*self.scope,self.customer_id,data)
        after=self.service.detail(*self.scope,self.customer_id)
        self.assertEqual(after['customer']['name'],'Novi naziv')
        self.assertEqual(after['customer']['phone_number'],before['customer']['phone_number'])
        self.assertEqual(before['appointments'],after['appointments'])
        with self.assertRaises(CustomerConflict):self.service.rename(*self.scope,self.customer_id,data)
