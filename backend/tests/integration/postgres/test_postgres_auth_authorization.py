import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresAuthorization(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text, select, func
        from core.database import engine
        from sqlalchemy.orm import sessionmaker
        from models import AuthSession
        from repositories.postgres import TenantRepository, SalonRepository, EmployeeRepository, UserRepository
        from services.auth.session_policy import issue_token, token_digest
        from services.auth.session_service import DUMMY_HASH
        self.assertIn(engine.url.host, ('localhost', '127.0.0.1', '::1'))
        self.assertEqual(engine.url.database, 'reservix_dev')
        conn = engine.connect()
        self.addCleanup(conn.close)
        tx = conn.begin()
        self.addCleanup(tx.rollback)
        self.assertEqual(conn.scalar(text('SELECT current_database()')), 'reservix_dev')
        factory = sessionmaker(bind=conn, autoflush=False, expire_on_commit=False,
                               join_transaction_mode='create_savepoint')
        self.session = factory()
        self.addCleanup(self.session.close)
        s = self.session
        tenants = TenantRepository(s)
        salons = SalonRepository(s)
        employees = EmployeeRepository(s)
        self.repo = UserRepository(s)
        self.tenant = tenants.create(name='Auth tenant A').id
        self.other = tenants.create(name='Auth tenant B').id
        def salon(t, name):
            return salons.create(tenant_id=t, name=name, city='Mostar', country='BA',
                                 currency='BAM', timezone='Europe/Sarajevo').id
        self.salon = salon(self.tenant, 'Auth salon A')
        self.second = salon(self.tenant, 'Auth salon A2')
        self.foreign = salon(self.other, 'Auth salon B')
        self.employee = employees.create(tenant_id=self.tenant, salon_id=self.salon, name='Auth worker').id
        self.colleague = employees.create(tenant_id=self.tenant, salon_id=self.salon, name='Auth colleague').id
        def user(superadmin=False):
            u = self.repo.create(email=f'{uuid4().hex}@example.com')
            u.password_hash = DUMMY_HASH
            u.is_super_admin = superadmin
            now = s.scalar(select(func.clock_timestamp()))
            token = issue_token()
            s.add(AuthSession(token_digest=token_digest(token), user_id=u.id,
                              created_at=now, expires_at=now + timedelta(hours=12)))
            s.flush()
            return u.id, token
        self.owner, self.owner_token = user()
        self.worker, self.worker_token = user()
        self.superadmin, self.super_token = user(True)
        self.unassigned, self.unassigned_token = user()
        self.repo.assign_membership(user_id=self.owner, tenant_id=self.tenant, role='owner')
        self.repo.assign_membership(user_id=self.worker, tenant_id=self.tenant, role='employee',
                                    salon_id=self.salon, employee_id=self.employee)

    def auth(self, token):
        from services.auth.authorization_service import AuthorizationService
        return AuthorizationService(self.session, token)

    def test_owner_scope_and_superadmin(self):
        from services.auth.authorization_service import AccessDenied
        owner = self.auth(self.owner_token)
        self.assertEqual(owner.require_tenant_management(self.tenant).user_id, self.owner)
        owner.require_salon_management(self.tenant, self.second)
        owner.require_employee_access(self.tenant, self.salon, self.colleague)
        for args in ((self.other, self.foreign), (self.tenant, self.foreign), (self.other, self.salon)):
            with self.assertRaises(AccessDenied):
                owner.require_salon_management(*args)
        with self.assertRaises(AccessDenied):
            owner.require_superadmin()
        self.auth(self.super_token).require_superadmin()
        self.auth(self.super_token).require_salon_management(self.other, self.foreign)

    def test_employee_and_unassigned_scope(self):
        from services.auth.authorization_service import AccessDenied
        worker = self.auth(self.worker_token)
        worker.require_employee_access(self.tenant, self.salon, self.employee)
        for args in ((self.tenant, self.salon, self.colleague), (self.tenant, self.second, self.employee),
                     (self.other, self.salon, self.employee)):
            with self.assertRaises(AccessDenied):
                worker.require_employee_access(*args)
        with self.assertRaises(AccessDenied):
            worker.require_salon_management(self.tenant, self.salon)
        with self.assertRaises(AccessDenied):
            self.auth(self.unassigned_token).require_salon_management(self.tenant, self.salon)

    def test_revocation_and_deactivation(self):
        from repositories.postgres import TenantRepository, EmployeeRepository
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        worker = self.auth(self.worker_token)
        worker.require_employee_access(self.tenant, self.salon, self.employee)
        self.repo.set_membership_active(self.worker, self.tenant, self.salon, is_active=False)
        with self.assertRaises(AccessDenied):
            worker.require_employee_access(self.tenant, self.salon, self.employee)
        self.repo.set_membership_active(self.worker, self.tenant, self.salon, is_active=True)
        EmployeeRepository(self.session).set_active(self.tenant, self.salon, self.employee, False)
        with self.assertRaises(AccessDenied):
            worker.require_employee_access(self.tenant, self.salon, self.employee)
        TenantRepository(self.session).update_status(self.tenant, 'suspended')
        with self.assertRaises(AccessDenied):
            self.auth(self.owner_token).require_tenant_management(self.tenant)
        self.repo.set_active(self.worker, False)
        with self.assertRaises(AuthenticationRequired):
            worker.require_authenticated()
        with self.assertRaises(AuthenticationRequired):
            self.auth('invalid').require_authenticated()
