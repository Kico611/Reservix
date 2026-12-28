import os
import unittest
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresDashboard(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text, select, func
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from models import AuthSession
        from repositories.postgres import (TenantRepository, SalonRepository, EmployeeRepository, UserRepository,
                                           AppointmentRepository, CustomerRepository, ServiceRepository, ScheduleRepository)
        from services.auth.session_policy import issue_token, token_digest
        from services.auth.session_service import DUMMY_HASH
        from services.postgres.admin.dashboard_service import DashboardService
        self.assertIn(engine.url.host, ('localhost','127.0.0.1','::1'))
        self.assertEqual(engine.url.database,'reservix_dev')
        conn=engine.connect(); self.addCleanup(conn.close)
        tx=conn.begin(); self.addCleanup(tx.rollback)
        self.assertEqual(conn.scalar(text('SELECT current_database()')),'reservix_dev')
        self.factory=sessionmaker(bind=conn,autoflush=False,expire_on_commit=False,join_transaction_mode='create_savepoint')
        # Monday 10:00 Sarajevo local time, independent of actual DB auth clock.
        self.now=datetime(2026,12,28,9,tzinfo=timezone.utc)
        self.service=DashboardService(self.factory,clock=lambda:self.now)
        with self.factory.begin() as s:
            tr,sr,er,ur=TenantRepository(s),SalonRepository(s),EmployeeRepository(s),UserRepository(s)
            self.a,self.b=tr.create(name='Dashboard A').id,tr.create(name='Dashboard B').id
            def salon(tid,name):
                return sr.create(tenant_id=tid,name=name,city='Mostar',country='BA',currency='BAM',timezone='Europe/Sarajevo').id
            self.s1,self.s2=salon(self.a,'A1'),salon(self.b,'B1')
            self.e1,self.e2,self.e3=(er.create(tenant_id=tid,salon_id=sid,name=name).id for tid,sid,name in [(self.a,self.s1,'Worker 1'),(self.a,self.s1,'Worker 2'),(self.b,self.s2,'Foreign')])
            def account():
                user=ur.create(email=uuid4().hex+'@example.com'); user.password_hash=DUMMY_HASH
                token=issue_token(); now=s.scalar(select(func.clock_timestamp()))
                s.add(AuthSession(token_digest=token_digest(token),user_id=user.id,created_at=now,expires_at=now+timedelta(hours=12))); s.flush()
                return user.id,token
            owner,self.owner_token=account(); worker,self.worker_token=account()
            ur.assign_membership(user_id=owner,tenant_id=self.a,role='owner')
            ur.assign_membership(user_id=worker,tenant_id=self.a,role='employee',salon_id=self.s1,employee_id=self.e1)
            for tid,sid,workers in [(self.a,self.s1,[self.e1,self.e2]),(self.b,self.s2,[self.e3])]:
                service_id=ServiceRepository(s).create(tenant_id=tid,salon_id=sid,name='Test service',duration_minutes=30,price=Decimal('20.50')).id
                customer_id=CustomerRepository(s).create(tenant_id=tid,full_name='Test client').id
                for worker_id in workers:
                    ServiceRepository(s).assign_to_employee(
                        tenant_id=tid,
                        salon_id=sid,
                        employee_id=worker_id,
                        service_id=service_id
                    )
                    ScheduleRepository(s).replace_working_hours(tenant_id=tid,salon_id=sid,employee_id=worker_id,day_of_week=0,intervals=[(time(9),time(17))])
                    AppointmentRepository(s).create(tenant_id=tid,salon_id=sid,employee_id=worker_id,service_id=service_id,customer_id=customer_id,starts_at=self.now+timedelta(hours=1),ends_at=self.now+timedelta(hours=1,minutes=30),currency='BAM',price=Decimal('20.50'),source='admin')
            ScheduleRepository(s).create_time_block(tenant_id=self.a,salon_id=self.s1,employee_id=self.e1,starts_at=self.now+timedelta(hours=3),ends_at=self.now+timedelta(hours=4),block_type='break')

    def test_owner_totals_and_scope(self):
        r=self.service.overview(self.owner_token,self.a,self.s1)
        self.assertEqual(r['counts']['confirmed'],2)
        self.assertEqual(r['active_employees'],2)
        self.assertEqual(r['capacity_minutes'],900)
        self.assertEqual(r['occupied_minutes'],60)
        self.assertEqual(r['remaining_free_minutes'],720)
        self.assertEqual(r['occupancy_percent'],6.7)
        self.assertEqual(r['booking_values'],[{'currency':'BAM','amount':'41.00'}])
        self.assertEqual({a['employee_name'] for a in r['upcoming']},{'Worker 1','Worker 2'})

    def test_employee_scope(self):
        r=self.service.overview(self.worker_token,self.a,self.s1,self.e1)
        self.assertEqual(r['counts']['confirmed'],1)
        self.assertEqual(r['capacity_minutes'],420)
        self.assertEqual(r['remaining_free_minutes'],330)
        self.assertIsNone(r['booking_values']); self.assertIsNone(r['unpriced_count'])
        self.assertEqual([a['employee_name'] for a in r['upcoming']],['Worker 1'])

    def test_cross_tenant_and_employee_forbidden(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        for args in [(self.owner_token,self.b,self.s2,None),(self.worker_token,self.a,self.s1,None),
                     (self.worker_token,self.a,self.s1,self.e2),(self.worker_token,self.b,self.s2,self.e3)]:
            with self.subTest(args=args[1:]), self.assertRaises(AccessDenied):
                self.service.overview(*args)
        with self.assertRaises(AuthenticationRequired):
            self.service.overview(None,self.a,self.s1)
