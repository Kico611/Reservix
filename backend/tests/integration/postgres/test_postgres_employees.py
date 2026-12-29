import os
import unittest
from uuid import UUID
import test_postgres_dashboard as fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS')=='1','PostgreSQL tests disabled')
class TestPostgresEmployees(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.employee_service import EmployeeAdminService
        fixture.TestPostgresDashboard.setUp(self)
        self.service=EmployeeAdminService(self.factory,clock=lambda:self.now)
        self.scope=(self.owner_token,self.a,self.s1)

    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()
        super().tearDownClass()

    def rows(self):
        return self.service.list(*self.scope)['employees']

    def test_list_and_scope(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        self.assertEqual({e['id'] for e in self.rows()},{str(self.e1),str(self.e2)})
        for scope in [(self.worker_token,self.a,self.s1),(self.owner_token,self.b,self.s2)]:
            with self.assertRaises(AccessDenied): self.service.list(*scope)
            with self.assertRaises(AccessDenied): self.service.create(*scope,'Denied',None)
        with self.assertRaises(AuthenticationRequired): self.service.list(None,self.a,self.s1)

    def test_create_edit_and_reactivate(self):
        eid=self.service.create(*self.scope,' New Worker ','+387 63 123 456')['id']
        row=next(e for e in self.rows() if e['id']==eid)
        self.assertEqual(row['name'],'New Worker');self.assertIsNone(row['account'])
        self.service.update(*self.scope,UUID(eid),{'name':'Updated','phone_number':None,'active':'no','version':row['version']})
        row=next(e for e in self.rows() if e['id']==eid)
        self.assertEqual(row['name'],'Updated');self.assertFalse(row['active'])
        self.service.update(*self.scope,UUID(eid),{'name':'Updated','active':'yes','version':row['version']})
        self.assertTrue(next(e for e in self.rows() if e['id']==eid)['active'])

    def test_conflict_and_stale(self):
        from services.postgres.admin.employee_service import EmployeeConflict
        row=next(e for e in self.rows() if e['id']==str(self.e1))
        for version in [row['version'],'stale']:
            with self.assertRaises(EmployeeConflict):self.service.update(*self.scope,self.e1,{'name':row['name'],'active':'no','version':version})
        self.assertTrue(next(e for e in self.rows() if e['id']==str(self.e1))['active'])

    def test_owner_can_work_without_second_account(self):
        from services.postgres.admin.workspace_service import WorkspaceService
        from sqlalchemy import select, func
        from models import User, Membership
        with self.factory() as session:
            counts = tuple(session.scalar(select(func.count()).select_from(model)) for model in (User, Membership))
        eid=self.service.create(*self.scope,'Owner as worker',None)['id']
        row=next(e for e in self.rows() if e['id']==eid)
        self.assertIsNone(row['account']);self.assertFalse(row['is_self'])
        self.assertEqual(WorkspaceService(self.factory).list_workspaces(self.owner_token)['workspaces'][0]['role'],'owner')
        with self.factory() as session:
            self.assertEqual(counts, tuple(session.scalar(select(func.count()).select_from(model)) for model in (User, Membership)))

    def test_optional_account_provisioning(self):
        from services.auth.account_service import AuthAccountService, AccountConflict
        from uuid import uuid4
        eid=UUID(self.service.create(*self.scope,'Login worker',None)['id'])
        accounts=AuthAccountService(self.factory)
        args=dict(email=uuid4().hex+'@example.com',full_name='Login worker',role='employee',tenant_id=self.a,salon_id=self.s1,employee_id=eid)
        issued=accounts.create_account(self.owner_token,**args)
        self.assertTrue(issued['setup_token'])
        row=next(e for e in self.rows() if e['id']==str(eid))
        self.assertEqual(row['account']['state'],'setup');self.assertTrue(row['account']['can_reset'])
        with self.assertRaises(AccountConflict):accounts.create_account(self.owner_token,**{**args,'email':uuid4().hex+'@example.com'})
        self.service.update(*self.scope,eid,{'name':row['name'],'active':'no','version':row['version']})
        row=next(e for e in self.rows() if e['id']==str(eid))
        self.assertEqual(row['account']['state'],'inactive');self.assertFalse(row['account']['can_reset'])

    def test_create_with_access_is_atomic(self):
        from uuid import uuid4
        from services.postgres.admin.employee_service import EmployeeConflict
        email=uuid4().hex+'@example.com'
        result=self.service.create(*self.scope,'Access worker',None,email)
        self.assertTrue(result['setup_token'])
        row=next(e for e in self.rows() if e['id']==result['id'])
        self.assertEqual(row['account']['email'],email)
        self.assertEqual(row['account']['state'],'setup')
        count=len(self.rows())
        with self.assertRaises(EmployeeConflict):self.service.create(*self.scope,'Duplicate email',None,email)
        self.assertEqual(len(self.rows()),count)

    def test_create_with_access_denied_to_employee(self):
        from services.auth.authorization_service import AccessDenied
        from uuid import uuid4
        with self.assertRaises(AccessDenied):
            self.service.create(self.worker_token,self.a,self.s1,'Denied',None,uuid4().hex+'@example.com')
