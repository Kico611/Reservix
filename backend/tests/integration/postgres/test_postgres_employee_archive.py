import os
import unittest
from datetime import timedelta
from uuid import UUID
import test_postgres_dashboard as fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestEmployeeArchive(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.employee_service import EmployeeAdminService
        fixture.TestPostgresDashboard.setUp(self)
        self.service = EmployeeAdminService(self.factory, clock=lambda: self.now)
        self.scope = (self.owner_token, self.a, self.s1)

    def row(self, eid):
        return next(e for e in self.service.list(*self.scope)['employees'] if e['id'] == str(eid))

    def test_archive_unused_and_cannot_reactivate(self):
        from models import Employee
        from services.postgres.admin.employee_service import EmployeeConflict
        eid = UUID(self.service.create(*self.scope, 'Temporary', None)['id'])
        self.service.archive(*self.scope, eid, self.row(eid)['version'])
        self.assertNotIn(str(eid), [e['id'] for e in self.service.list(*self.scope)['employees']])
        with self.factory() as s:
            row = s.get(Employee, eid)
            self.assertFalse(row.is_active)
            self.assertIsNotNone(row.archived_at)
            version = row.updated_at.isoformat()
        with self.assertRaises(EmployeeConflict):
            self.service.update(*self.scope, eid, {'name':'Temporary','active':'yes','version':version})
        with self.assertRaises(EmployeeConflict):
            self.service.archive(*self.scope, eid, version)

    def test_pending_appointments_prevent_archive(self):
        from services.postgres.admin.employee_service import EmployeeConflict
        with self.assertRaises(EmployeeConflict):
            self.service.archive(*self.scope, self.e1, self.row(self.e1)['version'])
        self.now += timedelta(hours=1,minutes=10)
        with self.assertRaises(EmployeeConflict):
            self.service.archive(*self.scope, self.e1, self.row(self.e1)['version'])
        self.assertTrue(self.row(self.e1)['active'])

    def test_stale_and_unauthorized(self):
        from services.postgres.admin.employee_service import EmployeeConflict
        from services.auth.authorization_service import AccessDenied
        with self.assertRaises(EmployeeConflict):
            self.service.archive(*self.scope, self.e1, 'stale')
        for scope in [(self.worker_token,self.a,self.s1),(self.owner_token,self.b,self.s2)]:
            with self.assertRaises(AccessDenied):
                self.service.archive(*scope,self.e1,self.row(self.e1)['version'])

    def test_preserves_history_revokes_membership_and_catalog(self):
        from sqlalchemy import select
        from models import Appointment, Membership, EmployeeService
        from services.postgres.admin.calendar_service import CalendarService
        from services.postgres.admin.service_admin import ServiceAdminService
        from services.auth.authorization_service import AccessDenied
        self.now += timedelta(hours=2)
        catalog = ServiceAdminService(self.factory)
        before = catalog.list(*self.scope)['services'][0]['version']
        self.service.archive(*self.scope,self.e1,self.row(self.e1)['version'])
        with self.factory() as s:
            a = s.scalar(select(Appointment).where(Appointment.employee_id == self.e1))
            self.assertIsNotNone(a)
            self.assertFalse(s.scalar(select(Membership).where(Membership.employee_id == self.e1)).is_active)
            self.assertFalse(s.scalar(select(EmployeeService).where(EmployeeService.employee_id == self.e1)).is_active)
        cal = CalendarService(self.factory, clock=lambda:self.now)
        data = cal.overview(*self.scope,None,self.now.date(),'day')
        self.assertIn(str(self.e1), [a['employee_id'] for a in data['days'][0]['appointments']])
        self.assertNotIn(str(self.e1), [e['id'] for e in data['employees']])
        with self.assertRaises(AccessDenied):
            cal.overview(self.worker_token,self.a,self.s1,self.e1,self.now.date(),'day')
        result = catalog.list(*self.scope)
        self.assertNotIn(str(self.e1),[w['id'] for w in result['employees']])
        self.assertNotIn(str(self.e1),[a['employee_id'] for s in result['services'] for a in s['assignments']])
        self.assertNotEqual(before,result['services'][0]['version'])
