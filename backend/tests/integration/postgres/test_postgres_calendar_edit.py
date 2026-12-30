import os
import unittest
from datetime import datetime, timedelta
from uuid import UUID
import test_postgres_dashboard as fixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresCalendarEdit(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        from core.database import engine
        engine.dispose()
        super().tearDownClass()
    def setUp(self):
        from services.postgres.admin.calendar_service import CalendarService
        fixture.TestPostgresDashboard.setUp(self)
        self.service=CalendarService(self.factory,clock=lambda:self.now)
        self.day=self.now.date()
        self.scope=(self.owner_token,self.a,self.s1)

    def entries(self):
        return self.service.overview(*self.scope,None,self.day,'day')['days'][0]['appointments']

    def first(self):
        return next(a for a in self.entries() if a['employee_id']==str(self.e1))

    def test_move_preserves_identity_and_scope(self):
        a=self.first(); aid=UUID(a['id']); sid=UUID(a['service_id'])
        slots=self.service.move_slots(*self.scope,aid,self.e2,sid,self.day)
        slot=next(s for s in slots if datetime.fromisoformat(s['starts_at']) > self.now+timedelta(hours=1,minutes=30))
        result=self.service.move(*self.scope,aid,self.e2,sid,{**slot,'version':a['version']})
        self.assertEqual(result['id'],a['id'])
        current=next(row for row in self.entries() if row['id']==a['id'])
        self.assertEqual(current['employee_id'],str(self.e2)); self.assertEqual(current['source'],a['source'])
        self.assertEqual(current['customer_name'],a['customer_name']); self.assertEqual(len(self.entries()),2)
        self.assertEqual(datetime.fromisoformat(current['starts_at']),datetime.fromisoformat(slot['starts_at']))

    def test_old_interval_excluded_and_conflict_rolls_back(self):
        from services.postgres.booking.exceptions import SlotUnavailableError
        a=self.first(); aid=UUID(a['id']); sid=UUID(a['service_id'])
        slots=self.service.move_slots(*self.scope,aid,self.e1,sid,self.day)
        self.assertIn(datetime.fromisoformat(a['starts_at']),[datetime.fromisoformat(s['starts_at']) for s in slots])
        with self.assertRaises(SlotUnavailableError):
            self.service.move(*self.scope,aid,self.e2,sid,{'starts_at':a['starts_at'],'ends_at':a['ends_at'],'price':a['price'],'currency':a['currency'],'version':a['version']})
        self.assertEqual(self.first()['id'],a['id'])

    def test_notes_and_stale_version(self):
        from services.postgres.booking.exceptions import BookingOfferChangedError
        a=self.first(); aid=UUID(a['id'])
        self.service.edit_notes(*self.scope,aid,a['version'],'Updated note')
        self.assertEqual(self.first()['notes'],'Updated note')
        with self.assertRaises(BookingOfferChangedError):
            self.service.edit_notes(*self.scope,aid,a['version'],'Stale edit')
        self.assertEqual(self.first()['notes'],'Updated note')

    def test_blocks_conflict_and_remove(self):
        from services.postgres.booking.exceptions import SlotUnavailableError
        data=dict(start_date=str(self.day),start_time='15:00',end_date=str(self.day),end_time='16:00',block_type='break',reason='demo')
        result=self.service.add_block(*self.scope,self.e1,data)
        with self.assertRaises(SlotUnavailableError): self.service.add_block(*self.scope,self.e1,data)
        with self.assertRaises(SlotUnavailableError): self.service.add_block(*self.scope,self.e1,{**data,'start_time':'11:00','end_time':'11:30'})
        day=self.service.overview(*self.scope,None,self.day,'day')['days'][0]
        self.assertIn(result['id'],[b['id'] for s in day['shifts'] for b in s['blocks']])
        self.service.remove_block(*self.scope,self.e1,UUID(result['id']))
        day=self.service.overview(*self.scope,None,self.day,'day')['days'][0]
        self.assertNotIn(result['id'],[b['id'] for s in day['shifts'] for b in s['blocks']])

    def test_full_day_block_includes_last_day_and_restores_slots(self):
        from zoneinfo import ZoneInfo
        day = self.day + timedelta(days=7)
        sid = UUID(self.first()['service_id'])
        self.assertTrue(self.service.slots(*self.scope,self.e1,sid,day))
        data = dict(start_date=str(day-timedelta(days=1)),start_time='00:00',
                    end_date=str(day+timedelta(days=1)),end_time='00:00',block_type='vacation')
        result = self.service.add_block(*self.scope,self.e1,data)
        self.assertEqual(self.service.slots(*self.scope,self.e1,sid,day),[])
        overview = self.service.overview(*self.scope,None,day,'day')['days'][0]
        block = next(b for s in overview['shifts'] for b in s['blocks'] if b['id']==result['id'])
        self.assertEqual(datetime.fromisoformat(block['full_end']).astimezone(ZoneInfo('Europe/Sarajevo')).date(),day+timedelta(days=1))
        self.service.remove_block(*self.scope,self.e1,UUID(result['id']))
        self.assertTrue(self.service.slots(*self.scope,self.e1,sid,day))

    def test_today_sick_leave_preserves_confirmed_booking(self):
        from services.postgres.booking.exceptions import SlotUnavailableError
        data=dict(start_date=str(self.day),start_time='00:00',end_date=str(self.day+timedelta(days=1)),
                  end_time='00:00',block_type='sick_leave')
        with self.assertRaises(SlotUnavailableError):
            self.service.add_block(*self.scope,self.e1,data)
        self.assertEqual(len(self.entries()),2)

    def test_employee_and_foreign_denied(self):
        from services.auth.authorization_service import AccessDenied
        a=next(a for a in self.entries() if a['employee_id']==str(self.e2)); aid=UUID(a['id']); sid=UUID(a['service_id'])
        for token,tenant,salon in [(self.worker_token,self.a,self.s1),(self.owner_token,self.b,self.s2)]:
            with self.assertRaises(AccessDenied): self.service.move_slots(token,tenant,salon,aid,self.e1,sid,self.day)
            with self.assertRaises(AccessDenied): self.service.edit_notes(token,tenant,salon,aid,a['version'],'Forbidden')
            with self.assertRaises(AccessDenied): self.service.add_block(token,tenant,salon,self.e2,{})

    def test_service_change_and_reminder_ledger_preserved(self):
        from decimal import Decimal
        from uuid import uuid4
        from models import Appointment, AppointmentReminder
        from repositories.postgres import ServiceRepository, ChannelRepository
        from sqlalchemy import select, func
        a=self.first(); aid=UUID(a['id'])
        with self.factory.begin() as s:
            services=ServiceRepository(s)
            service=services.create(tenant_id=self.a,salon_id=self.s1,name='New service',duration_minutes=45,price=Decimal('35.00'))
            services.assign_to_employee(tenant_id=self.a,salon_id=self.s1,employee_id=self.e1,service_id=service.id,custom_duration_minutes=60,custom_price=Decimal('42.00'))
            sid=service.id
            channels=ChannelRepository(s)
            channel=channels.create(name='Calendar reminder test',provider='whapi',provider_channel_id=uuid4().hex,phone_number=f'+387{uuid4().int % 10**9:09d}',credential_ref='env:CALENDAR_TEST',channel_type='dedicated',status='active')
            channels.link_salon(tenant_id=self.a,salon_id=self.s1,channel_id=channel.id)
            row=s.get(Appointment,aid); row.channel_id=channel.id;row.source='whatsapp';s.flush()
            channel_id=channel.id
            due=row.starts_at-timedelta(days=1)
            s.add(AppointmentReminder(appointment_id=aid,channel_id=channel.id,due_at=due))
        a=self.first()
        slots=self.service.move_slots(*self.scope,aid,self.e1,sid,self.day)
        slot=next(s for s in slots if datetime.fromisoformat(s['starts_at'])>self.now+timedelta(hours=1,minutes=30))
        self.assertEqual(slot['duration_minutes'],60);self.assertEqual(Decimal(slot['price']),Decimal('42.00'))
        result=self.service.move(*self.scope,aid,self.e1,sid,{**slot,'version':a['version']})
        self.assertTrue(result['reminder_recorded']); self.assertEqual(result['id'],str(aid))
        with self.factory() as s:
            row=s.get(Appointment,aid);ledger=s.get(AppointmentReminder,aid)
            self.assertEqual(row.channel_id,channel_id);self.assertEqual(row.source,'whatsapp');self.assertEqual(row.service_id,sid)
            self.assertEqual(ledger.due_at,due);self.assertEqual(ledger.channel_id,channel_id)
            self.assertEqual(s.scalar(select(func.count()).select_from(AppointmentReminder).where(AppointmentReminder.appointment_id==aid)),1)
