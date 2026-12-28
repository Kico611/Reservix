import asyncio
import os
import unittest
from unittest.mock import AsyncMock
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestMultiChannelRuntimePostgres(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from models.whatsapp_channel import WhatsAppChannel
        self.assertIn(engine.url.host, {'localhost', '127.0.0.1', '::1'})
        self.factory = SessionLocal
        self.engine = engine
        self.ids = [uuid4(), uuid4()]
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text('SELECT current_database()')), 'reservix_dev')
            for i, cid in enumerate(self.ids):
                session.add(WhatsAppChannel(id=cid, name=f'Multi-channel fixture {i}',
                    provider='whapi', provider_channel_id=str(uuid4()),
                    phone_number=f'+3876300000{i}', credential_ref=f'env:RESERVIX_WHATSAPP_TEST_{i}',
                    channel_type='shared', status='active'))
        self.addCleanup(self.cleanup_channels)

    def cleanup_channels(self):
        from sqlalchemy import delete
        from models.whatsapp_channel import WhatsAppChannel
        from models.outbound_message import OutboundMessage
        from models.delivery_receipt import DeliveryReceipt
        with self.factory.begin() as session:
            session.execute(delete(DeliveryReceipt).where(DeliveryReceipt.channel_id.in_(self.ids)))
            session.execute(delete(OutboundMessage).where(OutboundMessage.channel_id.in_(self.ids)))
            session.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id.in_(self.ids)))

    def test_validate_explicit_channels_and_independent_secrets(self):
        from services.postgres.runtime.multi_channel_runtime import validate_channels
        from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
        from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator
        resolver = EnvironmentCredentialResolver({'RESERVIX_WHATSAPP_TEST_0': 'test-token-0',
                                                  'RESERVIX_WHATSAPP_TEST_1': 'test-token-1'})
        auth = WebhookAuthenticator({WebhookAuthenticator.variable_name(cid): str(i)*40
                                     for i, cid in enumerate(self.ids)})
        args = dict(session_factory=self.factory, engine=self.engine, channel_ids=self.ids,
                    outbox=True, reminders=True, resolver=resolver, authenticator=auth)
        plans = validate_channels(**args)
        self.assertEqual([p.channel_id for p in plans], self.ids)
        self.assertFalse(any(p.reminders for p in plans))
        resolver.environ['RESERVIX_WHATSAPP_TEST_1'] = 'test-token-0'
        with self.assertRaisesRegex(RuntimeError, 'independent credentials'):
            validate_channels(**args)

    async def test_blocked_channel_does_not_stop_other_channel(self):
        from services.postgres.runtime.multi_channel_runtime import ChannelJob, run_group
        from services.postgres.runtime.outbox_worker import OutboxWorker
        from repositories.postgres.outbox_repository import OutboxRepository
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        from integrations.whatsapp.v2.gateway import WhatsAppGateway
        from integrations.whatsapp.v2.contracts import SendResult
        from models.outbound_message import OutboundMessage
        with self.factory.begin() as session:
            repo = OutboxRepository(session)
            row_ids = [repo.enqueue(channel_id=cid, inbound_message_id='same-source',
                       recipient_type='phone', recipient_value='+38763123456', text='Test').id
                       for cid in self.ids]
            ChannelCircuitRepository(session).record_error(self.ids[0], 'http_401')
        gateway = AsyncMock(spec=WhatsAppGateway)
        gateway.send_text.return_value = SendResult(self.ids[1], 'multi-test-provider-id', 'sent')
        workers = [OutboxWorker(session_factory=self.factory, gateway=gateway, channel_id=cid)
                   for cid in self.ids]
        stop = asyncio.Event()
        done = set()
        async def tick(worker):
            try:
                return await worker.run_once()
            finally:
                done.add(worker.channel_id)
                if len(done) == 2:
                    stop.set()
        jobs = [ChannelJob(w.channel_id, 'outbox', lambda w=w: tick(w), 1) for w in workers]
        await asyncio.wait_for(run_group(jobs, stop, asyncio.Semaphore(2)), 20)
        with self.factory() as session:
            self.assertEqual(session.get(OutboundMessage, row_ids[0]).status, 'pending')
            self.assertEqual(session.get(OutboundMessage, row_ids[1]).status, 'sent')
        gateway.send_text.assert_awaited_once()
        self.assertEqual(gateway.send_text.await_args.kwargs['channel'].id, self.ids[1])
