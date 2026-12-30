import os
import unittest
from uuid import UUID
from decimal import Decimal
import test_postgres_dashboard as fixture

@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS')=='1','PostgreSQL tests disabled')
class TestPostgresServices(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.service_admin import ServiceAdminService
        fixture.TestPostgresDashboard.setUp(self)
        self.service=ServiceAdminService(self.factory)
        self.scope=(self.owner_token,self.a,self.s1)
    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()
        super().tearDownClass()
    def data(self, **changes):
        return {'name':'Nova usluga','description':None,'duration_minutes':30,'price':'25.00','active':True,'assignments':[{'employee_id':str(self.e1),'custom_duration_minutes':45,'custom_price':'30.00'},{'employee_id':str(self.e2),'custom_duration_minutes':None,'custom_price':None}],**changes}
    def row(self,id):
        return next(s for s in self.service.list(*self.scope)['services'] if s['id']==str(id))
    def save(self,id,**changes):
        row=self.row(id)
        data={k:row[k] for k in ('name','description','duration_minutes','price','active','assignments','version')}
        return self.service.save(*self.scope,UUID(str(id)),{**data,**changes})
    def test_scope(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        for scope in [(self.worker_token,self.a,self.s1),(self.owner_token,self.b,self.s2)]:
            with self.assertRaises(AccessDenied):self.service.list(*scope)
            with self.assertRaises(AccessDenied):self.service.save(*scope,None,self.data())
        with self.assertRaises(AuthenticationRequired):self.service.list(None,self.a,self.s1)
    def test_create_and_effective_values(self):
        from repositories.postgres import ServiceRepository
        sid=UUID(self.service.save(*self.scope,None,self.data())['id'])
        with self.factory() as session:
            options={x.employee_id:x for x in ServiceRepository(session).list_employees_for_service(self.a,self.s1,sid)}
            self.assertEqual((options[self.e1].duration_minutes,options[self.e1].price),(45,Decimal('30.00')))
            self.assertEqual((options[self.e2].duration_minutes,options[self.e2].price),(30,Decimal('25.00')))
        self.save(sid,duration_minutes=60,price='35.00')
        with self.factory() as session:
            options={x.employee_id:x for x in ServiceRepository(session).list_employees_for_service(self.a,self.s1,sid)}
            self.assertEqual(options[self.e1].duration_minutes,45)
            self.assertEqual((options[self.e2].duration_minutes,options[self.e2].price),(60,Decimal('35.00')))
    def test_deactivate_assignment_preserves_booking(self):
        from sqlalchemy import select
        from models import Appointment, EmployeeService
        from repositories.postgres import ServiceRepository
        row=self.service.list(*self.scope)['services'][0];sid=UUID(row['id'])
        with self.factory() as s:
            before=[(a.id,a.starts_at,a.ends_at,a.price,a.status) for a in s.scalars(select(Appointment).where(Appointment.service_id==sid).order_by(Appointment.id))]
        self.assertTrue(before)
        self.save(sid,assignments=[],duration_minutes=45,price='100.00',active=False)
        with self.factory() as s:
            self.assertEqual(before,[(a.id,a.starts_at,a.ends_at,a.price,a.status) for a in s.scalars(select(Appointment).where(Appointment.service_id==sid).order_by(Appointment.id))])
            self.assertFalse(s.get(EmployeeService,(self.e1,sid)).is_active)
            self.assertEqual(ServiceRepository(s).list_employees_for_service(self.a,self.s1,sid),[])
    def test_stale_version_duplicate_and_cross_salon(self):
        from services.postgres.admin.service_admin import ServiceConflict
        sid=UUID(self.service.save(*self.scope,None,self.data())['id']);row=self.row(sid)
        self.save(sid,assignments=[])
        with self.assertRaises(ServiceConflict):self.save(sid,version=row['version'])
        with self.assertRaises(ServiceConflict):self.service.save(*self.scope,None,self.data(name='nova USLUGA'))
        with self.assertRaises(ValueError):self.service.save(*self.scope,None,self.data(name='Foreign',assignments=[{'employee_id':str(self.e3),'custom_duration_minutes':None,'custom_price':None}]))
        self.assertEqual(len(self.service.list(*self.scope)['services']),2)
    def test_inactive_employee_cannot_be_newly_assigned(self):
        from models import Employee
        from services.postgres.admin.service_admin import ServiceConflict
        with self.factory.begin() as s:s.get(Employee,self.e1).is_active=False
        with self.assertRaises(ServiceConflict):self.service.save(*self.scope,None,self.data())
        self.assertEqual(len(self.service.list(*self.scope)['services']),1)

    def test_bookable_catalog_and_archive(self):
        from repositories.postgres import ServiceRepository
        from services.postgres.admin.service_admin import ServiceConflict
        from models import Service, Employee
        sid=UUID(self.service.save(*self.scope,None,self.data(assignments=[]))['id'])
        with self.factory() as session:
            repo=ServiceRepository(session)
            self.assertNotIn(sid,{s.id for s in repo.list_by_salon(self.a,self.s1,bookable_only=True)})
        self.save(sid,assignments=self.data()['assignments'])
        with self.factory() as session:
            self.assertIn(sid,{s.id for s in ServiceRepository(session).list_by_salon(self.a,self.s1,bookable_only=True)})
        with self.assertRaises(ServiceConflict):
            self.service.archive(*self.scope,sid,{'version':self.row(sid)['version']})
        self.save(sid,assignments=[])
        version=self.row(sid)['version']
        self.service.archive(*self.scope,sid,{'version':version})
        self.assertNotIn(str(sid),{s['id'] for s in self.service.list(*self.scope)['services']})
        with self.factory() as session:
            self.assertFalse(session.get(Service,sid).is_active)
            self.assertIsNotNone(session.get(Service,sid).archived_at)
        with self.assertRaises(ServiceConflict):
            self.service.archive(*self.scope,sid,{'version':version})

    def test_bookable_excludes_inactive_workers(self):
        from repositories.postgres import ServiceRepository
        from models import Employee
        sid=UUID(self.service.save(*self.scope,None,self.data())['id'])
        with self.factory.begin() as session:
            session.get(Employee,self.e1).is_active=False
            session.get(Employee,self.e2).is_active=False
        with self.factory() as session:
            self.assertNotIn(sid,{s.id for s in ServiceRepository(session).list_by_salon(self.a,self.s1,bookable_only=True)})

    def test_archive_preserves_history(self):
        from models import Appointment, Service
        from sqlalchemy import select
        from services.postgres.admin.service_admin import ServiceConflict
        sid=UUID(self.service.list(*self.scope)['services'][0]['id'])
        self.save(sid,assignments=[])
        # Set the historical fixture bookings terminal, independent of wall clock.
        with self.factory.begin() as session:
            rows=list(session.scalars(select(Appointment).where(Appointment.service_id==sid)))
            ids={a.id for a in rows}
            for a in rows:a.status='completed'
        self.service.archive(*self.scope,sid,{'version':self.row(sid)['version']})
        with self.factory() as session:
            self.assertEqual(ids,{a.id for a in session.scalars(select(Appointment).where(Appointment.service_id==sid))})
            self.assertIsNotNone(session.get(Service,sid).archived_at)
