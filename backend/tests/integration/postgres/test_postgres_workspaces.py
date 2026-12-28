import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresWorkspaces(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text, select, func
        from sqlalchemy.orm import sessionmaker
        from core.database import engine
        from models import AuthSession
        from repositories.postgres import TenantRepository, SalonRepository, EmployeeRepository, UserRepository
        from services.auth.session_policy import issue_token, token_digest
        from services.auth.session_service import DUMMY_HASH
        from services.postgres.admin.workspace_service import WorkspaceService
        self.assertIn(engine.url.host, ('localhost','127.0.0.1','::1'))
        self.assertEqual(engine.url.database, 'reservix_dev')
        conn = engine.connect()
        self.addCleanup(conn.close)
        tx = conn.begin()
        self.addCleanup(tx.rollback)
        self.assertEqual(conn.scalar(text('SELECT current_database()')), 'reservix_dev')
        self.factory = sessionmaker(bind=conn, autoflush=False, expire_on_commit=False,
                                   join_transaction_mode='create_savepoint')
        self.service = WorkspaceService(self.factory)
        with self.factory.begin() as s:
            tr, sr, er, ur = TenantRepository(s), SalonRepository(s), EmployeeRepository(s), UserRepository(s)
            self.a, self.b = tr.create(name='Workspace A').id, tr.create(name='Workspace B').id
            def salon(tenant, name):
                return sr.create(tenant_id=tenant,name=name,city='Mostar',country='BA',currency='BAM',timezone='Europe/Sarajevo').id
            self.s1,self.s2,self.foreign = salon(self.a,'Salon 1'),salon(self.a,'Salon 2'),salon(self.b,'Salon 3')
            self.e1 = er.create(tenant_id=self.a,salon_id=self.s1,name='Worker 1').id
            self.e2 = er.create(tenant_id=self.b,salon_id=self.foreign,name='Worker 2').id
            def account(superadmin=False):
                user = ur.create(email=uuid4().hex+'@example.com')
                user.password_hash = DUMMY_HASH
                user.is_super_admin = superadmin
                token = issue_token()
                now = s.scalar(select(func.clock_timestamp()))
                s.add(AuthSession(token_digest=token_digest(token),user_id=user.id,created_at=now,expires_at=now+timedelta(hours=12)))
                s.flush()
                return user.id,token
            owner,self.owner_token = account()
            worker,self.worker_token = account()
            self.mixed,self.mixed_token = account()
            _,self.super_token = account(True)
            _,self.empty_token = account()
            for uid in (owner,self.mixed):
                ur.assign_membership(user_id=uid,tenant_id=self.a,role='owner')
            ur.assign_membership(user_id=worker,tenant_id=self.a,role='employee',salon_id=self.s1,employee_id=self.e1)
            ur.assign_membership(user_id=self.mixed,tenant_id=self.b,role='employee',salon_id=self.foreign,employee_id=self.e2)

    def test_owner_and_employee_scope(self):
        owner = self.service.list_workspaces(self.owner_token)
        self.assertFalse(owner['is_super_admin'])
        self.assertEqual({w['salon_id'] for w in owner['workspaces']},{str(self.s1),str(self.s2)})
        self.assertTrue(all(w['role']=='owner' and w['employee_id'] is None for w in owner['workspaces']))
        worker = self.service.list_workspaces(self.worker_token)['workspaces']
        self.assertEqual(len(worker),1)
        self.assertEqual(worker[0]['employee_id'],str(self.e1))
        self.assertEqual(worker[0]['salon_id'],str(self.s1))

    def test_mixed_roles_and_revocation(self):
        from repositories.postgres import TenantRepository, UserRepository
        rows = self.service.list_workspaces(self.mixed_token)['workspaces']
        self.assertEqual({(w['salon_id'],w['role']) for w in rows},{(str(self.s1),'owner'),(str(self.s2),'owner'),(str(self.foreign),'employee')})
        with self.factory.begin() as s:
            TenantRepository(s).update_status(self.a,'suspended')
            UserRepository(s).set_membership_active(self.mixed,self.b,self.foreign,is_active=False)
        self.assertEqual(self.service.list_workspaces(self.mixed_token)['workspaces'],[])

    def test_superadmin_unassigned_and_expired(self):
        from services.auth.authorization_service import AuthenticationRequired
        self.assertEqual(self.service.list_workspaces(self.super_token),{'is_super_admin':True,'workspaces':[]})
        self.assertEqual(self.service.list_workspaces(self.empty_token),{'is_super_admin':False,'workspaces':[]})
        with self.assertRaises(AuthenticationRequired):
            self.service.list_workspaces(None)
