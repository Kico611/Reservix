import os
import unittest
from datetime import date, time
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresSqlQueryReview(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        self.assertIn(engine.url.host, {'localhost','127.0.0.1','::1'})
        self.assertEqual(engine.url.database, 'reservix_dev')
        self.session = SessionLocal()
        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)
        self.assertEqual(self.session.scalar(text('SELECT current_database()')), 'reservix_dev')

    def test_indexes_exist_and_are_valid(self):
        from sqlalchemy import text
        expected = {'ix_appointments_channel_reminder', 'ix_outbound_messages_channel_pending_id',
                    'ix_outbound_messages_channel_monitor', 'ix_outbound_messages_channel_lookup_age'}
        rows = self.session.execute(text("""SELECT c.relname, i.indisvalid, i.indisready
            FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=current_schema()""")).all()
        self.assertTrue(expected <= {name for name, valid, ready in rows if valid and ready})

    def test_override_range_and_tenant_isolation(self):
        from repositories.postgres import TenantRepository, SalonRepository, EmployeeRepository, ScheduleRepository
        s = self.session
        tenant = TenantRepository(s).create(name='SQL review '+str(uuid4()))
        salon = SalonRepository(s).create(tenant_id=tenant.id, name='SQL review', city='Mostar', country='BA', currency='BAM', timezone='Europe/Sarajevo')
        employee = EmployeeRepository(s).create(tenant_id=tenant.id, salon_id=salon.id, name='SQL review employee')
        repo = ScheduleRepository(s)
        scope = dict(tenant_id=tenant.id, salon_id=salon.id, employee_id=employee.id)
        repo.set_override(**scope, target_date=date(2027,1,17), is_day_off=True)
        repo.set_override(**scope, target_date=date(2027,1,18), is_day_off=True)
        repo.set_override(**scope, target_date=date(2027,1,19), start_time=time(10), end_time=time(12))
        repo.set_override(**scope, target_date=date(2027,1,20), is_day_off=True)
        rows = repo.list_overrides(**scope, start_date=date(2027,1,18), end_date=date(2027,1,19))
        self.assertEqual([r.date for r in rows], [date(2027,1,18), date(2027,1,19)])
        self.assertTrue(rows[0].is_day_off)
        self.assertEqual(rows[1].start_time,time(10))
        self.assertEqual(repo.list_overrides(uuid4(), salon.id, employee.id, date(2027,1,18), date(2027,1,19)), [])
        self.assertEqual(repo.list_overrides(tenant.id, uuid4(), employee.id, date(2027,1,18), date(2027,1,19)), [])
        with self.assertRaises(ValueError):
            repo.list_overrides(**scope, start_date=date(2027,1,19), end_date=date(2027,1,18))
