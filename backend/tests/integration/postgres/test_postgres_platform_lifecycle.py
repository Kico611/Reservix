import os
import unittest
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select, func
from models import Salon, ConversationSession, OutboundMessage, Appointment, AuthSession
from models.platform_event import PlatformEvent
from repositories.postgres import ChannelRepository, UserRepository
from repositories.postgres.outbox_repository import OutboxRepository
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.postgres.admin.platform_salons import PlatformSalonService, LifecycleConflict, PlatformConflict
from test_postgres_workspaces import TestPostgresWorkspaces as _WorkspaceFixture
from test_postgres_dashboard import TestPostgresDashboard as _DashboardFixture


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformLifecycle(unittest.TestCase):
    setUp = _WorkspaceFixture.setUp

    def salon(self, sid):
        return next(x for x in PlatformSalonService(self.factory).list_all(self.super_token)['salons'] if x['id']==str(sid))

    def tenant(self, tid):
        return next(x for x in PlatformSalonService(self.factory).list_all(self.super_token)['tenants'] if x['id']==str(tid))

    def set_salon(self, sid, status):
        return PlatformSalonService(self.factory).set_salon_status(self.super_token, sid, {'status':status,'version':self.salon(sid)['version']})

    def set_tenant(self, tid, status):
        return PlatformSalonService(self.factory).set_tenant_status(self.super_token, tid, {'status':status,'version':self.tenant(tid)['version']})

    def shared_channel(self):
        with self.factory.begin() as s:
            repo=ChannelRepository(s)
            cid=repo.create(name='Lifecycle shared',provider='whapi',provider_channel_id=uuid4().hex,
                phone_number='+387'+str(uuid4().int)[:10],credential_ref='env:RESERVIX_WHATSAPP_TEST',channel_type='shared',status='active').id
            repo.link_salon(tenant_id=self.a,salon_id=self.s1,channel_id=cid)
            repo.link_salon(tenant_id=self.b,salon_id=self.foreign,channel_id=cid)
            now=s.scalar(select(func.clock_timestamp()))
            for sid,number in [(self.s1,'+38761111111'),(self.foreign,'+38762222222')]:
                s.add(ConversationSession(channel_id=cid,salon_id=sid,sender_type='phone',sender=number,state='idle',context={},expires_at=now+timedelta(minutes=10)))
        return cid

    def test_shared_channel_and_scope_preserved(self):
        cid=self.shared_channel()
        svc=PlatformSalonService(self.factory)
        old=self.salon(self.s1)
        result=self.set_salon(self.s1,'inactive')
        self.assertFalse(result['is_active'])
        self.assertEqual({x['salon_id'] for x in self.service.list_workspaces(self.owner_token)['workspaces']},{str(self.s2)})
        self.assertEqual(self.service.list_workspaces(self.worker_token)['workspaces'],[])
        with self.factory() as s:
            self.assertEqual([r.id for r in ChannelRepository(s).get_active_salons(cid)],[self.foreign])
            self.assertEqual(ChannelRepository(s).get_by_id(cid).status,'active')
            self.assertEqual(list(s.scalars(select(ConversationSession.salon_id).where(ConversationSession.channel_id==cid))),[self.foreign])
            with self.assertRaises(AccessDenied):
                AuthorizationService(s,self.owner_token).require_salon_management(self.a,self.s1)
        with self.assertRaises(PlatformConflict):
            svc.set_salon_status(self.super_token,self.s1,{'status':'active','version':old['version']})
        self.assertTrue(self.set_salon(self.s1,'active')['is_active'])
        with self.factory() as s:
            self.assertEqual({r.id for r in ChannelRepository(s).get_active_salons(cid)},{self.s1,self.foreign})
            self.assertCountEqual(list(s.scalars(select(PlatformEvent.action).where(PlatformEvent.entity_id==self.s1))),['activated','deactivated'])

    def test_outbox_conflict_does_not_delete_messages(self):
        cid=self.shared_channel()
        with self.factory.begin() as s:
            mid=OutboxRepository(s).enqueue(channel_id=cid,inbound_message_id=uuid4().hex,recipient_type='phone',recipient_value='+38762222222',text='Other salon reply').id
        with self.assertRaises(LifecycleConflict) as e:
            self.set_salon(self.s1,'inactive')
        self.assertEqual(e.exception.code,'channel_outbox_busy')
        self.assertTrue(self.salon(self.s1)['is_active'])
        with self.factory() as s:
            self.assertEqual(s.get(OutboundMessage,mid).status,'pending')

    def test_tenant_status_preserves_individual_salon_flags(self):
        self.set_salon(self.s1,'inactive')
        self.set_tenant(self.a,'suspended')
        self.assertEqual(self.service.list_workspaces(self.owner_token)['workspaces'],[])
        with self.assertRaises(LifecycleConflict) as e:
            self.set_salon(self.s1,'active')
        self.assertEqual(e.exception.code,'tenant_inactive')
        self.set_tenant(self.a,'active')
        self.assertFalse(self.salon(self.s1)['is_active'])
        self.assertTrue(self.salon(self.s2)['is_active'])
        self.assertEqual({x['salon_id'] for x in self.service.list_workspaces(self.owner_token)['workspaces']},{str(self.s2)})
        self.assertTrue(self.salon(self.foreign)['is_active'])

    def test_owner_and_employee_cannot_mutate_platform_status(self):
        svc=PlatformSalonService(self.factory)
        for token in (self.owner_token,self.worker_token,self.empty_token):
            with self.assertRaises(AccessDenied):
                svc.set_salon_status(token,self.s1,{'status':'inactive','version':self.salon(self.s1)['version']})
            with self.assertRaises(AccessDenied):
                svc.set_tenant_status(token,self.a,{'status':'inactive','version':self.tenant(self.a)['version']})


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestLifecycleAppointments(unittest.TestCase):
    setUp=_DashboardFixture.setUp

    def test_future_appointment_blocks_both_status_changes(self):
        from services.auth.session_policy import issue_token,token_digest
        from services.auth.session_service import DUMMY_HASH
        with self.factory.begin() as s:
            user=UserRepository(s).create(email=uuid4().hex+'@example.com')
            user.password_hash=DUMMY_HASH;user.is_super_admin=True
            token=issue_token(); now=s.scalar(select(func.clock_timestamp()))
            s.add(AuthSession(token_digest=token_digest(token),user_id=user.id,created_at=now,expires_at=now+timedelta(hours=12)))
            for a in s.scalars(select(Appointment).where(Appointment.salon_id==self.s1)):
                a.starts_at=now+timedelta(days=1);a.ends_at=now+timedelta(days=1,minutes=30)
        svc=PlatformSalonService(self.factory);rows=svc.list_all(token)
        salon=next(x for x in rows['salons'] if x['id']==str(self.s1));tenant=next(x for x in rows['tenants'] if x['id']==str(self.a))
        for method,ident,version in [(svc.set_salon_status,self.s1,salon['version']),(svc.set_tenant_status,self.a,tenant['version'])]:
            with self.assertRaises(LifecycleConflict) as e:
                method(token,ident,{'status':'inactive','version':version})
            self.assertEqual(e.exception.code,'upcoming_appointments')
        with self.factory() as s:
            self.assertTrue(s.get(Salon,self.s1).is_active)
            self.assertEqual(len(list(s.scalars(select(Appointment).where(Appointment.salon_id==self.s1,Appointment.status=='confirmed')))),2)


del _WorkspaceFixture,_DashboardFixture

@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestLifecycleLocks(unittest.TestCase):
    def test_shared_concurrency_and_exclusive_transition(self):
        from core.database import engine
        from core.platform_lifecycle_lock import lifecycle_shared,lifecycle_try_exclusive
        from sqlalchemy import text
        self.assertIn(engine.url.host,('localhost','127.0.0.1','::1'))
        self.assertEqual(engine.url.database,'reservix_dev')
        key=uuid4()
        with engine.connect() as a, engine.connect() as b:
            with a.begin(),b.begin():
                self.assertEqual(a.scalar(text('SELECT current_database()')),'reservix_dev')
                self.assertEqual(b.scalar(text('SELECT current_database()')),'reservix_dev')
                lifecycle_shared(a,'channel',key)
                lifecycle_shared(b,'channel',key)
                self.assertFalse(lifecycle_try_exclusive(b,'channel',key))
                self.assertTrue(lifecycle_try_exclusive(b,'channel',uuid4()))
            with b.begin():
                self.assertTrue(lifecycle_try_exclusive(b,'channel',key))
            with a.begin():
                self.assertTrue(lifecycle_try_exclusive(a,'channel',key))
