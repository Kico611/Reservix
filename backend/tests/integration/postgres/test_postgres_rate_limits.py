import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch
from uuid import uuid4

@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestPostgresRateLimits(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal, engine
        from models.whatsapp_channel import WhatsAppChannel
        from services.postgres.messaging.webhook_processor import WebhookProcessor
        self.assertIn(engine.url.host, {"localhost", "127.0.0.1", "::1"})
        self.factory = SessionLocal
        self.ids = [uuid4(), uuid4()]
        self.provider_key = 'test-' + uuid4().hex
        self.now = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
        with self.factory.begin() as s:
            self.assertEqual(s.scalar(text("SELECT current_database()")), "reservix_dev")
            for cid in self.ids:
                s.add(WhatsAppChannel(id=cid, name="Rate limit fixture", provider="whapi",
                    provider_channel_id=str(uuid4()), phone_number="+38763000001",
                    credential_ref="test", channel_type="shared", status="active"))
        self.addCleanup(self.cleanup)
        self.handler = Mock()
        self.processor = WebhookProcessor(session_factory=self.factory,
            message_handler=self.handler, clock=lambda: self.now)
        self.channel = self.processor.get_channel(self.ids[0])
        # Fixed DB-budget time for deterministic tests, not a production setting.
        self.pinned = patch('repositories.postgres.rate_limit_repository.minute_window', return_value=(99999999, 20))
        self.pinned.start()
        self.addCleanup(self.pinned.stop)

    def cleanup(self):
        from sqlalchemy import delete
        from models import WhatsAppChannel, ProcessedWebhookMessage, OutboundMessage
        from models.rate_limit_bucket import RateLimitBucket
        with self.factory.begin() as s:
            s.execute(delete(ProcessedWebhookMessage).where(ProcessedWebhookMessage.channel_id.in_(self.ids)))
            s.execute(delete(OutboundMessage).where(OutboundMessage.channel_id.in_(self.ids)))
            s.execute(delete(RateLimitBucket).where(RateLimitBucket.subject == self.provider_key))
            s.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id.in_(self.ids)))

    def message(self, sender='+38763123456', seconds=0):
        from integrations.whatsapp.v2.contracts import IncomingMessage, WhatsAppRecipient
        return IncomingMessage(channel_id=self.channel.id, provider_message_id=str(uuid4()),
            sender=WhatsAppRecipient('phone', sender), timestamp=self.now+timedelta(seconds=seconds),
            message_type='text', text='Test')

    def consume(self, quotas, cost=1):
        from repositories.postgres.rate_limit_repository import RateLimitRepository
        with self.factory.begin() as s:
            return RateLimitRepository(s).consume(quotas, cost=cost)

    def test_concurrent_admission(self):
        from core.rate_limit_policy import Quota
        quota = Quota('inbound_channel', str(self.ids[0]), 3, self.ids[0])
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.consume((quota,)), range(8)))
        self.assertEqual(results.count(0), 3)
        self.assertEqual(results.count(20), 5)

    def test_reset_on_next_window(self):
        from core.rate_limit_policy import Quota
        q = Quota('inbound_channel', str(self.ids[0]), 1, self.ids[0])
        self.assertEqual(self.consume((q,)), 0)
        self.assertEqual(self.consume((q,)), 20)
        with patch('repositories.postgres.rate_limit_repository.minute_window', return_value=(100000000, 60)):
            self.assertEqual(self.consume((q,)), 0)

    def test_provider_denial_rolls_back_channel_budget(self):
        from core.rate_limit_policy import Quota
        from models.rate_limit_bucket import RateLimitBucket
        provider = Quota('outbound_provider', self.provider_key, 1)
        first, second = (Quota('outbound_channel', str(cid), 2, cid) for cid in self.ids)
        self.assertEqual(self.consume((first, provider)), 0)
        self.assertEqual(self.consume((second, provider)), 20)
        with self.factory() as s:
            self.assertIsNone(s.get(RateLimitBucket, (second.scope, second.subject)))
        self.assertEqual(self.consume((second,)), 0)

    def test_sender_limit_dedup_and_no_watermark_advance(self):
        from models import ProcessedWebhookMessage
        from models.inbound_message_watermark import InboundMessageWatermark
        with patch('core.rate_limit_policy.INBOUND_SENDER_LIMIT', 1):
            first, spam, other = self.message(), self.message(seconds=10), self.message('+38763123457')
            r = self.processor.process_batch(channel=self.channel, messages=(first, first, spam, spam, other))
            self.assertEqual((r.processed, r.duplicates, r.ignored), (2, 2, 1))
            self.assertEqual(self.handler.call_count, 2)
            with self.factory() as s:
                self.assertEqual(s.get(ProcessedWebhookMessage, (self.channel.id, spam.provider_message_id)).disposition, 'rate_limited')
                w = s.get(InboundMessageWatermark, (self.channel.id, 'phone', '+38763123456'))
                self.assertEqual(w.last_message_at, first.timestamp)

    def test_channel_overload_does_not_claim_messages(self):
        from core.rate_limit_policy import InboundRateLimited
        from models import ProcessedWebhookMessage
        with patch('core.rate_limit_policy.INBOUND_CHANNEL_LIMIT', 2):
            a, b, c = (self.message() for _ in range(3))
            self.assertEqual(self.processor.process_batch(channel=self.channel, messages=(a,b)).processed, 2)
            with self.assertRaises(InboundRateLimited):
                self.processor.process_message(channel=self.channel, message=c)
            with self.factory() as s:
                self.assertIsNone(s.get(ProcessedWebhookMessage, (self.channel.id, c.provider_message_id)))
            self.assertEqual(self.handler.call_count, 2)

    def test_outbound_deferred_without_attempt_or_circuit(self):
        from core.rate_limit_policy import Quota
        from repositories.postgres.outbox_repository import OutboxRepository
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        from models import OutboundMessage
        cid = self.ids[0]
        q = Quota('outbound_channel', str(cid), 1, cid)
        self.assertEqual(self.consume((q,)), 0)
        with self.factory.begin() as s:
            mid = OutboxRepository(s).enqueue(channel_id=cid, inbound_message_id='rate-test',
                recipient_type='phone', recipient_value='+38763123456', text='Test').id
            claim = OutboxDispatchRepository(s).claim_next(channel_id=cid)
        # Keep the provider budget test-local; never set a future window on the real provider row.
        with patch('repositories.postgres.outbox_dispatch_repository.outbound_quotas', return_value=(q,)):
            with self.factory.begin() as s:
                self.assertFalse(OutboxDispatchRepository(s).prepare_send(claim))
        with self.factory() as s:
            row = s.get(OutboundMessage, mid)
            self.assertEqual((row.status, row.attempts, row.last_error_code), ('pending', 0, 'local_rate_limit'))
            self.assertIsNone(row.claim_token)
            self.assertGreater(row.available_at, row.updated_at)
            self.assertFalse(ChannelCircuitRepository(s).is_blocked(cid))

    def test_handler_rollback_refunds_sender_not_admission(self):
        from core.rate_limit_policy import inbound_channel_quota, sender_quota
        from models.rate_limit_bucket import RateLimitBucket
        from models import ProcessedWebhookMessage
        msg = self.message()
        self.handler.side_effect = RuntimeError('simulated transaction failure')
        with self.assertRaises(RuntimeError):
            self.processor.process_message(channel=self.channel, message=msg)
        user = sender_quota(self.channel.id, 'phone', '+38763123456')
        channel = inbound_channel_quota(self.channel.id)
        with self.factory() as s:
            self.assertIsNone(s.get(ProcessedWebhookMessage, (self.channel.id, msg.provider_message_id)))
            self.assertIsNone(s.get(RateLimitBucket, (user.scope, user.subject)))
            self.assertEqual(s.get(RateLimitBucket, (channel.scope, channel.subject)).used, 1)
        self.handler.side_effect = None
        self.assertTrue(self.processor.process_message(channel=self.channel, message=msg))
