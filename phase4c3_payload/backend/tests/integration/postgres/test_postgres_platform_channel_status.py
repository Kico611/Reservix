import os
import unittest
from unittest.mock import patch
from uuid import uuid4
import test_postgres_workspaces as fixtures


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformChannelStatus(unittest.TestCase):
    def setUp(self):
        fixtures.TestPostgresWorkspaces.setUp(self)
        from repositories.postgres.channel_repository import ChannelRepository
        from services.postgres.admin.platform_channels import PlatformChannelService
        from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator
        self.service=PlatformChannelService(self.factory)
        env='RESERVIX_WHATSAPP_TEST_'+uuid4().hex.upper()
        with self.factory.begin() as s:
            c=ChannelRepository(s).create(name='Status test',provider='whapi',provider_channel_id=uuid4().hex,
                phone_number='+12025550199',credential_ref='env:'+env,channel_type='shared',status='active')
            self.cid=c.id
        self.env={env:uuid4().hex,WebhookAuthenticator.variable_name(self.cid):uuid4().hex}
        patcher=patch.dict(os.environ,self.env); patcher.start(); self.addCleanup(patcher.stop)

    def row(self):
        return next(r for r in self.service.list_all(self.super_token)['channels'] if r['id']==str(self.cid))

    def change(self,status,*,token=None,allowed=True,version=None,confirmed='yes'):
        return self.service.set_status(self.super_token if token is None else token,self.cid,
            status=status,version=self.row()['version'] if version is None else version,
            webhook_confirmed=confirmed,runtime_allowed=allowed)

    def test_deactivate_and_reactivate_audited_preserve_link(self):
        from sqlalchemy import select
        from models import SalonChannel, Salon
        from models.platform_event import PlatformEvent
        self.service.link(self.super_token,self.cid,self.s1)
        with patch.object(self.service,'check_configuration') as probe:
            self.change('inactive'); probe.assert_not_called()
        self.assertEqual(self.row()['status'],'inactive')
        with patch.object(self.service,'check_configuration',return_value={'configuration_verified':True}) as probe:
            self.change('active'); probe.assert_called_once_with(self.super_token,self.cid)
        self.assertEqual(self.row()['status'],'active')
        with self.factory() as s:
            self.assertTrue(s.get(SalonChannel,(self.cid,self.s1)).is_active)
            self.assertTrue(s.get(Salon,self.s1).is_active)
            events=set(s.scalars(select(PlatformEvent.action).where(PlatformEvent.entity_id==self.cid)))
            self.assertTrue({'channel_activated','channel_deactivated'}<=events)

    def test_denied_scope_stale_and_failed_probe(self):
        from services.auth.authorization_service import AccessDenied
        from services.postgres.admin.platform_salons import LifecycleConflict
        with patch.object(self.service,'check_configuration') as probe:
            with self.assertRaises(AccessDenied):self.change('inactive',token=self.owner_token)
            for kwargs,reason in [({'allowed':False},'runtime_not_allowed'),({'version':'stale'},'channel_changed')]:
                with self.assertRaises(LifecycleConflict) as e:self.change('inactive',**kwargs)
                self.assertEqual(e.exception.code,reason)
            probe.assert_not_called()
        self.change('inactive')
        with patch.object(self.service,'check_configuration',return_value={'configuration_verified':False}):
            with self.assertRaises(LifecycleConflict) as e:self.change('active')
            self.assertEqual(e.exception.code,'configuration_not_verified')
        self.assertEqual(self.row()['status'],'inactive')

    def test_pending_blocks_without_deleting(self):
        from repositories.postgres.outbox_repository import OutboxRepository
        from models import OutboundMessage
        from services.postgres.admin.platform_salons import LifecycleConflict
        with self.factory.begin() as s:
            row=OutboxRepository(s).enqueue(channel_id=self.cid,inbound_message_id=uuid4().hex,
                recipient_type='phone',recipient_value='+12025550199',text='Test only')
            ident=row.id
        with self.assertRaises(LifecycleConflict) as e:self.change('inactive')
        self.assertEqual(e.exception.code,'channel_outbox_busy')
        with self.factory() as s:self.assertEqual(s.get(OutboundMessage,ident).status,'pending')
        self.assertEqual(self.row()['status'],'active')

    def test_activation_rejects_missing_local_credentials(self):
        from services.postgres.admin.platform_salons import LifecycleConflict
        self.change('inactive')
        env=next(k for k in self.env if k.startswith('RESERVIX_WHATSAPP_'))
        with patch.dict(os.environ,{env:''}), patch.object(self.service,'check_configuration',return_value={'configuration_verified':True}):
            with self.assertRaises(LifecycleConflict) as e:self.change('active')
            self.assertEqual(e.exception.code,'configuration_not_verified')
        self.assertEqual(self.row()['status'],'inactive')

    def test_future_booking_blocks_deactivation(self):
        from datetime import timedelta
        from decimal import Decimal
        from sqlalchemy import select, func
        from models import Appointment, WhatsAppChannel
        from repositories.postgres import AppointmentRepository, CustomerRepository, ServiceRepository
        from services.postgres.admin.platform_salons import LifecycleConflict
        self.service.link(self.super_token,self.cid,self.s1)
        with self.factory.begin() as s:
            now=s.scalar(select(func.clock_timestamp()))
            service=ServiceRepository(s).create(tenant_id=self.a,salon_id=self.s1,
                name='Status test service',duration_minutes=30,price=Decimal('20.00'))
            ServiceRepository(s).assign_to_employee(tenant_id=self.a,salon_id=self.s1,
                employee_id=self.e1,service_id=service.id)
            customer=CustomerRepository(s).create(tenant_id=self.a,full_name='Status test client')
            appt=AppointmentRepository(s).create(tenant_id=self.a,salon_id=self.s1,
                employee_id=self.e1,service_id=service.id,customer_id=customer.id,
                starts_at=now+timedelta(days=1),ends_at=now+timedelta(days=1,minutes=30),
                currency='BAM',price=Decimal('20.00'),source='admin')
            appt_id=appt.id
        with self.assertRaises(LifecycleConflict) as e:self.change('inactive')
        self.assertEqual(e.exception.code,'upcoming_appointments')
        with self.factory() as s:
            self.assertEqual(s.get(Appointment,appt_id).status,'confirmed')
            self.assertEqual(s.get(WhatsAppChannel,self.cid).status,'active')
