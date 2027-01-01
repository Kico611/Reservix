import os
import unittest
from uuid import UUID
from test_postgres_workspaces import TestPostgresWorkspaces as _Fixture
from sqlalchemy import select, func
from models import Salon
from models.platform_event import PlatformEvent
from services.auth.authorization_service import AccessDenied, AuthenticationRequired
from services.postgres.admin.platform_salons import PlatformSalonService, PlatformConflict


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformSalons(unittest.TestCase):
    setUp = _Fixture.setUp

    def test_provision_edit_and_audit(self):
        svc = PlatformSalonService(self.factory)
        new = svc.create(self.super_token, dict(name='New Salon', city='Split', country='HR', tenant_name='New Tenant'))
        self.assertEqual(new['currency'], 'EUR')
        self.assertEqual(new['timezone'], 'Europe/Zagreb')
        data = dict(name='Updated Salon', city='Split', address='Test 1', version=new['version'])
        saved = svc.update(self.super_token, UUID(new['id']), data)
        self.assertEqual(saved['name'], 'Updated Salon')
        with self.assertRaises(PlatformConflict):
            svc.update(self.super_token, UUID(new['id']), data)
        rows = svc.list_all(self.super_token)['salons']
        self.assertIn(str(self.foreign), {s['id'] for s in rows})
        self.assertEqual(next(s for s in rows if s['id'] == new['id'])['channels'], [])
        with self.factory() as session:
            actions = list(session.scalars(select(PlatformEvent.action).where(PlatformEvent.entity_id == UUID(new['id']))))
            self.assertCountEqual(actions, ['created', 'updated'])

    def test_non_platform_users_cannot_access_or_mutate(self):
        svc = PlatformSalonService(self.factory)
        body = dict(name='Denied', city='Mostar', country='BA', tenant_name='Denied')
        with self.factory() as session:
            count = session.scalar(select(func.count()).select_from(Salon))
        for token in (self.owner_token, self.worker_token, self.empty_token):
            with self.assertRaises(AccessDenied):
                svc.list_all(token)
            with self.assertRaises(AccessDenied):
                svc.create(token, body)
            with self.assertRaises(AccessDenied):
                svc.update(token, self.s1, dict(name='Denied', city='Mostar', version='invalid'))
        with self.assertRaises(AuthenticationRequired):
            svc.list_all(None)
        with self.factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(Salon)), count)

    def test_existing_tenant(self):
        svc = PlatformSalonService(self.factory)
        row = svc.create(self.super_token, dict(name='Additional Salon', city='Mostar', country='BA'), self.a)
        self.assertEqual(row['tenant_id'], str(self.a))


del _Fixture
