import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestOperationalMonitoring(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from models.whatsapp_channel import WhatsAppChannel
        self.assertIn(engine.url.host, {'localhost', '127.0.0.1', '::1'})
        self.factory = SessionLocal
        self.ids = [uuid4(), uuid4()]
        with self.factory.begin() as s:
            self.assertEqual(s.scalar(text('SELECT current_database()')), 'reservix_dev')
            for cid in self.ids:
                s.add(WhatsAppChannel(id=cid, name='Monitoring fixture', provider='whapi',
                    provider_channel_id=str(uuid4()), phone_number='+38763000001',
                    credential_ref='test', channel_type='shared', status='active'))
        self.addCleanup(self.cleanup)

    def cleanup(self):
        from sqlalchemy import delete
        from models.whatsapp_channel import WhatsAppChannel
        from models.outbound_message import OutboundMessage
        with self.factory.begin() as s:
            s.execute(delete(OutboundMessage).where(OutboundMessage.channel_id.in_(self.ids)))
            s.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id.in_(self.ids)))

    def alerts(self, cid):
        from sqlalchemy import select
        from models.operational_alert import OperationalAlert
        with self.factory() as s:
            return list(s.scalars(select(OperationalAlert).where(OperationalAlert.channel_id==cid)
                .order_by(OperationalAlert.opened_at, OperationalAlert.id)))

    def observe(self, *, ids=None, health=False, outbox=True):
        from sqlalchemy import func, select
        from repositories.postgres.monitoring_repository import MonitoringRepository
        with self.factory.begin() as s:
            MonitoringRepository(s).observe(channel_ids=self.ids if ids is None else ids,
                health=health, outbox=outbox, maintenance=False,
                now=s.scalar(select(func.clock_timestamp())))

    def test_dedup_resolve_reopen_and_channel_isolation(self):
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        with self.factory.begin() as s:
            ChannelCircuitRepository(s).record_error(self.ids[0], 'http_401')
        self.observe()
        self.observe()
        alerts = self.alerts(self.ids[0])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].observation_count, 2)
        self.assertTrue(alerts[0].intervention_required)
        self.assertEqual(self.alerts(self.ids[1]), [])
        with self.factory.begin() as s:
            ChannelCircuitRepository(s).clear(self.ids[0])
        self.observe()
        self.assertIsNotNone(self.alerts(self.ids[0])[0].resolved_at)
        with self.factory.begin() as s:
            ChannelCircuitRepository(s).record_error(self.ids[0], 'http_401')
        self.observe()
        alerts = self.alerts(self.ids[0])
        self.assertEqual(len(alerts), 2)
        self.assertEqual(sum(a.resolved_at is None for a in alerts), 1)

    def test_not_evaluated_does_not_resolve(self):
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        from models.whatsapp_channel import WhatsAppChannel
        with self.factory.begin() as s:
            ChannelCircuitRepository(s).record_error(self.ids[0], 'http_401')
        self.observe()
        with self.factory.begin() as s:
            ChannelCircuitRepository(s).clear(self.ids[0])
            s.get(WhatsAppChannel, self.ids[0]).status = 'suspended'
        self.observe()
        self.observe(ids=[self.ids[1]])
        self.observe(health=True, outbox=False)
        self.assertIsNone(self.alerts(self.ids[0])[0].resolved_at)

    def test_pending_and_unknown_unchanged(self):
        from sqlalchemy import func, select, update
        from repositories.postgres.outbox_repository import OutboxRepository
        from models.outbound_message import OutboundMessage
        with self.factory.begin() as s:
            repo = OutboxRepository(s)
            ids = [repo.enqueue(channel_id=self.ids[0], inbound_message_id=f'monitor-{i}',
                recipient_type='phone', recipient_value='+38763123456', text='Test').id for i in range(2)]
            now = s.scalar(select(func.clock_timestamp()))
            s.execute(update(OutboundMessage).where(OutboundMessage.id==ids[0]).values(created_at=now-timedelta(minutes=3)))
            s.execute(update(OutboundMessage).where(OutboundMessage.id==ids[1]).values(status='unknown'))
        self.observe()
        self.assertEqual({a.code for a in self.alerts(self.ids[0])}, {'outbox_pending_overdue','outbox_unknown'})
        with self.factory() as s:
            self.assertEqual([s.get(OutboundMessage, i).status for i in ids], ['pending','unknown'])
        self.assertEqual(self.alerts(self.ids[1]), [])

    def test_health_missing_then_observed(self):
        from sqlalchemy import func, select
        from integrations.whatsapp.v2.whapi_channel_health import HealthObservation, ChannelHealth
        from repositories.postgres.channel_health_repository import ChannelHealthRepository
        self.observe(health=True, outbox=False)
        self.assertEqual(self.alerts(self.ids[0])[0].code, 'health_missing')
        with self.factory.begin() as s:
            ChannelHealthRepository(s).record(self.ids[0], HealthObservation(ChannelHealth.AUTH, 200),
                checked_at=s.scalar(select(func.clock_timestamp())))
        self.observe(health=True, outbox=False)
        self.assertIsNotNone(self.alerts(self.ids[0])[0].resolved_at)
        self.assertIsNone(self.alerts(self.ids[1])[0].resolved_at)

    def test_global_lock_prevents_overlapping_cycle(self):
        from sqlalchemy import func, select
        from services.postgres.runtime.monitoring_scheduler import MonitoringScheduler, LOCK_KEY
        scheduler = MonitoringScheduler(session_factory=self.factory, channel_ids=self.ids, outbox=True)
        with self.factory.begin() as s:
            self.assertTrue(s.scalar(select(func.pg_try_advisory_xact_lock(func.hashtextextended(LOCK_KEY, 0)))))
            self.assertFalse(scheduler.run_once())
        self.assertEqual(self.alerts(self.ids[0]), [])
