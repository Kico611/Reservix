import os
import unittest
from datetime import datetime, timedelta
from uuid import UUID
import test_postgres_dashboard as fixture

@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestEmployeeAccess(unittest.TestCase):
    def setUp(self):
        from services.postgres.admin.calendar_service import CalendarService
        from services.postgres.admin.working_hours_admin import WorkingHoursAdminService
        fixture.TestPostgresDashboard.setUp(self)
        self.calendar=CalendarService(self.factory,clock=lambda:self.now)
        self.hours=WorkingHoursAdminService(self.factory,clock=lambda:self.now)
        self.worker=(self.worker_token,self.a,self.s1)
        self.owner=(self.owner_token,self.a,self.s1)
        self.day=self.now.date()

    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()

    def appointments(self):
        rows=self.calendar.overview(*self.owner,None,self.day,'day')['days'][0]['appointments']
        return (next(a for a in rows if a['employee_id']==str(e)) for e in (self.e1,self.e2))

    def test_catalog_and_slots_scoped(self):
        from services.auth.authorization_service import AccessDenied
        from repositories.postgres import ServiceRepository
        with self.factory.begin() as s:
            repo=ServiceRepository(s)
            foreign=repo.create(tenant_id=self.a,salon_id=self.s1,name='Only other worker',duration_minutes=30)
            repo.assign_to_employee(tenant_id=self.a,salon_id=self.s1,employee_id=self.e2,service_id=foreign.id)
            foreign_id=str(foreign.id)
        items=self.calendar.catalog(*self.worker)
        self.assertTrue(items)
        self.assertNotIn(foreign_id,[s['id'] for s in items])
        self.assertTrue(all(e['id']==str(self.e1) for s in items for e in s['employees']))
        sid=UUID(items[0]['id'])
        self.assertTrue(self.calendar.slots(*self.worker,self.e1,sid,self.day))
        with self.assertRaises(AccessDenied):self.calendar.slots(*self.worker,self.e2,sid,self.day)
        with self.assertRaises(AccessDenied):self.calendar.catalog(self.worker_token,self.b,self.s2)

    def test_employee_books_and_cancels_own(self):
        from services.auth.authorization_service import AccessDenied
        sid=UUID(self.calendar.catalog(*self.worker)[0]['id'])
        slot=next(s for s in self.calendar.slots(*self.worker,self.e1,sid,self.day) if datetime.fromisoformat(s['starts_at'])>self.now)
        body={**slot,'customer_name':'Employee booking'}
        with self.assertRaises(AccessDenied):self.calendar.book(*self.worker,self.e2,sid,body)
        result=self.calendar.book(*self.worker,self.e1,sid,body)
        rows=self.calendar.overview(*self.worker,self.e1,self.day,'day')
        self.assertTrue(rows['can_edit']);self.assertFalse(rows['can_manage'])
        row=next(a for a in rows['days'][0]['appointments'] if a['id']==result['id'])
        self.assertIsNone(row['price']);self.assertTrue(row['version'])
        self.assertEqual(self.calendar.status(*self.worker,UUID(row['id']),'cancelled',row['version'])['status'],'cancelled')

    def test_move_and_notes_own_only(self):
        from services.auth.authorization_service import AccessDenied
        a,b=self.appointments();aid,bid=UUID(a['id']),UUID(b['id']);sid=UUID(a['service_id'])
        with self.assertRaises(AccessDenied):self.calendar.move_slots(*self.worker,bid,self.e1,sid,self.day)
        with self.assertRaises(AccessDenied):self.calendar.move_slots(*self.worker,aid,self.e2,sid,self.day)
        with self.assertRaises(AccessDenied):self.calendar.edit_notes(*self.worker,bid,b['version'],'Denied')
        with self.assertRaises(AccessDenied):self.calendar.status(*self.worker,bid,'cancelled',b['version'])
        with self.assertRaises(AccessDenied):self.calendar.move(*self.worker,bid,self.e1,sid,{'version':b['version']})
        with self.assertRaises(AccessDenied):self.calendar.move(*self.worker,aid,self.e2,sid,{'version':a['version']})
        self.calendar.edit_notes(*self.worker,aid,a['version'],'Own note')
        own=self.calendar.overview(*self.worker,self.e1,self.day,'day')['days'][0]['appointments'][0]
        self.assertEqual(own['notes'],'Own note')
        slot=next(s for s in self.calendar.move_slots(*self.worker,aid,self.e1,sid,self.day) if datetime.fromisoformat(s['starts_at'])>self.now+timedelta(hours=1,minutes=30))
        self.calendar.move(*self.worker,aid,self.e1,sid,{**slot,'version':own['version']})
        self.assertEqual(next(x for x in self.appointments() if x['id']==a['id'])['starts_at'],slot['starts_at'])

    def test_own_blocks_and_cross_staff_denied(self):
        from services.auth.authorization_service import AccessDenied
        from services.postgres.booking.exceptions import AppointmentNotFoundError, SlotUnavailableError
        data=dict(start_date=str(self.day),end_date=str(self.day),start_time='15:00',end_time='16:00',block_type='break',reason='Own break')
        with self.assertRaises(AccessDenied):self.calendar.add_block(*self.worker,self.e2,data)
        own=self.calendar.add_block(*self.worker,self.e1,data)
        other=self.calendar.add_block(*self.owner,self.e2,data)
        with self.assertRaises(AccessDenied):self.calendar.remove_block(*self.worker,self.e2,UUID(other['id']))
        with self.assertRaises(AppointmentNotFoundError):self.calendar.remove_block(*self.worker,self.e1,UUID(other['id']))
        with self.assertRaises(SlotUnavailableError):self.calendar.add_block(*self.worker,self.e1,data)
        self.calendar.remove_block(*self.worker,self.e1,UUID(own['id']))
        self.calendar.remove_block(*self.owner,self.e2,UUID(other['id']))

    def test_working_hours_own_and_publication_owner_only(self):
        from services.auth.authorization_service import AccessDenied
        from services.postgres.admin.working_hours_admin import ScheduleConflict
        data=self.hours.overview(*self.worker,self.e1,self.day)
        self.assertTrue(data['can_edit']);self.assertFalse(data['can_manage'])
        body=dict(mode='standard',week=data['week'],version=data['version'],schedule=[[['09:00','18:00']]]+[[]]*6)
        with self.assertRaises(AccessDenied):self.hours.save(*self.worker,self.e2,body)
        with self.assertRaises(ScheduleConflict):self.hours.save(*self.worker,self.e1,{**body,'schedule':[[]]*7})
        self.hours.save(*self.worker,self.e1,body)
        updated=self.hours.overview(*self.worker,self.e1,self.day)
        self.assertEqual(updated['standard'][0],[['09:00','18:00']])
        self.hours.save(*self.worker,self.e1,dict(mode='week',week=updated['week'],version=updated['version'],schedule=[[['09:00','16:00']]]+[None]*6))
        self.assertEqual(self.hours.overview(*self.owner,self.e2,self.day)['standard'][0],[['09:00','17:00']])
        for payload in ({'action':'mode','manual':True,'expected_manual':False},{'action':'publish','week':data['week']}):
            with self.assertRaises(AccessDenied):self.hours.publication(*self.worker,payload)

    def test_own_no_show_and_restore(self):
        from services.auth.authorization_service import AccessDenied
        a,b=self.appointments();aid,bid=UUID(a['id']),UUID(b['id'])
        self.now+=timedelta(hours=2)
        with self.assertRaises(AccessDenied):self.calendar.status(*self.worker,bid,'no_show',b['version'])
        self.assertEqual(self.calendar.status(*self.worker,aid,'no_show',a['version'])['status'],'no_show')
        row=self.calendar.overview(*self.worker,self.e1,self.day,'day')['days'][0]['appointments'][0]
        self.assertEqual(self.calendar.status(*self.worker,aid,'completed',row['version'])['status'],'completed')

    def test_inactive_worker_cannot_edit(self):
        from services.auth.authorization_service import AccessDenied
        from models import Employee
        with self.factory.begin() as session:session.get(Employee,self.e1).is_active=False
        with self.assertRaises(AccessDenied):self.calendar.catalog(*self.worker)
        with self.assertRaises(AccessDenied):self.hours.overview(*self.worker,self.e1,self.day)
