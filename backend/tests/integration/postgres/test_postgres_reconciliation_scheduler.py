import os
import unittest
from datetime import timedelta
from uuid import uuid4


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPostgresReconciliationScheduler(unittest.TestCase):
    def setUp(self):
        from core.database import SessionLocal
        from sqlalchemy import text
        from repositories.postgres import ChannelRepository
        from services.postgres.runtime.reconciliation_scheduler import ReconciliationScheduler
        self.factory = SessionLocal
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text('SELECT current_database()')), 'reservix_dev')
            self.channel = ChannelRepository(session).create(name='Reconciliation scheduler test',
                provider='whapi', provider_channel_id=f'reconcile-scheduler-{uuid4()}',
                phone_number='+38763000001', credential_ref='test-secret',
                channel_type='shared', status='active').id
        self.addCleanup(self.cleanup)
        self.worker = ReconciliationScheduler(session_factory=self.factory, channel_id=self.channel)

    def cleanup(self):
        from sqlalchemy import delete
        from models import WhatsAppChannel
        from models.delivery_receipt import DeliveryReceipt
        from models.outbound_message import OutboundMessage
        with self.factory.begin() as session:
            session.execute(delete(DeliveryReceipt).where(DeliveryReceipt.channel_id == self.channel))
            session.execute(delete(OutboundMessage).where(OutboundMessage.channel_id == self.channel))
            session.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id == self.channel))

    def enqueue(self, *, age=10, status='sent', known=True, receipt=None):
        from sqlalchemy import func, select
        from repositories.postgres.outbox_repository import OutboxRepository
        from repositories.postgres.delivery_receipt_repository import DeliveryReceiptRepository
        with self.factory.begin() as session:
            now = session.scalar(select(func.clock_timestamp()))
            row = OutboxRepository(session).enqueue(channel_id=self.channel,
                inbound_message_id=str(uuid4()), recipient_type='phone',
                recipient_value='+38763123456', text='Test', options=[])
            row.status = status
            row.created_at = now - timedelta(minutes=age)
            row.sent_at = row.created_at if status == 'sent' else None
            row.provider_outbound_message_id = str(uuid4()) if known else None
            if receipt:
                DeliveryReceiptRepository(session).record(channel_id=self.channel,
                    provider_message_id=row.provider_outbound_message_id, status=receipt)
            session.flush()
            return row.id

    def age_job(self, outbox_id):
        from sqlalchemy import func, select
        from models.delivery_reconciliation_job import DeliveryReconciliationJob
        with self.factory.begin() as session:
            now = session.scalar(select(func.clock_timestamp()))
            job = session.get(DeliveryReconciliationJob, outbox_id)
            job.last_attempt_at = now - timedelta(minutes=2)
            job.next_check_at = now - timedelta(seconds=1)

    def test_filters(self):
        for kwargs in ({'age': 1}, {'age': 1500}, {'receipt': 'read'}, {'receipt': 'delivered'},
                       {'receipt': 'failed'}, {'status': 'unknown', 'known': False}, {'status': 'pending'}):
            self.enqueue(**kwargs)
        eligible = self.enqueue(receipt='accepted')
        self.assertEqual(self.worker._claim().outbox_id, eligible)
        self.assertIsNone(self.worker._claim())

    def test_persistent_rate_gate(self):
        from services.postgres.runtime.reconciliation_scheduler import ReconciliationScheduler
        first = self.enqueue(age=20)
        second = self.enqueue(age=10)
        self.assertEqual(self.worker._claim().outbox_id, first)
        other = ReconciliationScheduler(session_factory=self.factory, channel_id=self.channel)
        self.assertIsNone(other._claim())
        self.age_job(first)
        # Either due row is valid, but another call in this minute is blocked.
        self.assertIn(other._claim().outbox_id, (first, second))
        self.assertIsNone(self.worker._claim())

    def test_attempt_cap_and_unchanged_outbox(self):
        from models.outbound_message import OutboundMessage
        row_id = self.enqueue()
        for attempt in (1, 2, 3):
            claim = self.worker._claim()
            self.assertEqual((claim.outbox_id, claim.attempts), (row_id, attempt))
            self.age_job(row_id)
        self.assertIsNone(self.worker._claim())
        with self.factory() as session:
            row = session.get(OutboundMessage, row_id)
            self.assertEqual(row.status, 'sent')
            self.assertEqual(row.attempts, 0)

    def test_cooldown(self):
        first = self.enqueue(age=20)
        self.enqueue(age=10)
        claim = self.worker._claim()
        self.assertEqual(claim.outbox_id, first)
        self.worker._record_error(claim, 'lookup_http_429')
        self.age_job(first)
        self.assertIsNone(self.worker._claim())

    def test_outbound_pause_blocks_automatic_lookup(self):
        from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
        self.enqueue()
        with self.factory.begin() as session:
            ChannelCircuitRepository(session).record_error(self.channel, "http_401")
        self.assertIsNone(self.worker._claim())
        with self.factory.begin() as session:
            ChannelCircuitRepository(session).clear(self.channel)
        self.assertIsNotNone(self.worker._claim())

    def test_lookup_rate_limit_blocks_outbound(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        from repositories.postgres.outbox_repository import OutboxRepository
        self.enqueue()
        claim = self.worker._claim()
        self.worker._record_error(claim, 'lookup_http_429')
        with self.factory.begin() as session:
            row = OutboxRepository(session).enqueue(channel_id=self.channel,
                inbound_message_id=str(uuid4()), recipient_type='phone',
                recipient_value='+38763123456', text='Test pending')
            self.assertIsNone(OutboxDispatchRepository(session).claim_next(channel_id=self.channel))
            self.assertEqual(row.status, 'pending')
            self.assertEqual(row.attempts, 0)

    def test_competing_transaction_lock(self):
        from sqlalchemy import func, select
        self.enqueue()
        with self.factory.begin() as session:
            session.scalar(select(func.pg_advisory_xact_lock(func.hashtextextended(
                'reservix:delivery-lookup:' + str(self.channel), 0))))
            self.assertIsNone(self.worker._claim())
        self.assertIsNotNone(self.worker._claim())
