import os
import unittest
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1",
                     "PostgreSQL integration tests are disabled")
class TestPostgresOutboxWorker(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        from repositories.postgres import ChannelRepository
        from integrations.whatsapp.v2.gateway import WhatsAppGateway
        from services.postgres.runtime.outbox_worker import OutboxWorker

        self.factory = SessionLocal
        # Committed fixtures allow independent transactions and DB connections.
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text("SELECT current_database()")), "reservix_dev")
            channel = ChannelRepository(session).create(
                name="Outbox Worker Test", provider="whapi",
                provider_channel_id=f"worker-test-{uuid4()}",
                phone_number="+38763000001", credential_ref="test-secret",
                channel_type="dedicated", status="active",
            )
            self.channel_id = channel.id
        self.addCleanup(self.cleanup_channel)
        self.gateway = AsyncMock(spec=WhatsAppGateway)
        self.worker = OutboxWorker(session_factory=self.factory, gateway=self.gateway,
                                   channel_id=self.channel_id)

    def cleanup_channel(self):
        from sqlalchemy import delete
        from models import WhatsAppChannel
        from models.outbound_message import OutboundMessage
        from models.delivery_receipt import DeliveryReceipt
        with self.factory.begin() as session:
            session.execute(delete(DeliveryReceipt).where(DeliveryReceipt.channel_id == self.channel_id))
            session.execute(delete(OutboundMessage).where(OutboundMessage.channel_id == self.channel_id))
            session.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id == self.channel_id))

    def enqueue(self, recipient="+38763123456", text="Test poruka", options=None, allow_numeric=True):
        from repositories.postgres.outbox_repository import OutboxRepository
        with self.factory.begin() as session:
            row = OutboxRepository(session).enqueue(
                channel_id=self.channel_id, inbound_message_id=str(uuid4()),
                recipient_type="phone", recipient_value=recipient,
                text=text, options=options, allow_numeric_selection=allow_numeric,
            )
            return row.id

    def row(self, row_id):
        from models.outbound_message import OutboundMessage
        with self.factory() as session:
            return session.get(OutboundMessage, row_id)

    def claim(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        with self.factory.begin() as session:
            return OutboxDispatchRepository(session).claim_next(channel_id=self.channel_id)

    def shift_time(self, row_id, field):
        from sqlalchemy import func, update
        from models.outbound_message import OutboundMessage
        with self.factory.begin() as session:
            session.execute(update(OutboundMessage).where(OutboundMessage.id == row_id)
                            .values(**{field: func.clock_timestamp() - timedelta(seconds=5)}))

    def accepted(self, message_id="provider-test-id"):
        from integrations.whatsapp.v2.contracts import SendResult
        return SendResult(self.channel_id, message_id, "sent")

    async def test_send_success_and_no_resend(self):
        row_id = self.enqueue()

        async def send(**kwargs):
            # Another DB transaction sees the committed claim before HTTP.
            stored = self.row(row_id)
            self.assertEqual(stored.status, "sending")
            self.assertIsNotNone(stored.claim_token)
            return self.accepted()

        self.gateway.send_text.side_effect = send
        self.assertTrue(await self.worker.run_once())
        stored = self.row(row_id)
        self.assertEqual(stored.status, "sent")
        self.assertEqual(stored.attempts, 1)
        self.assertEqual(stored.provider_outbound_message_id, "provider-test-id")
        self.assertIsNotNone(stored.sent_at)
        self.assertIsNone(stored.claim_token)
        self.assertFalse(await self.worker.run_once())
        self.gateway.send_text.assert_awaited_once()

    async def test_api_receipts_and_early_webhook(self):
        from repositories.postgres.delivery_receipt_repository import DeliveryReceiptRepository
        row_id = self.enqueue()
        async def send(**kwargs):
            with self.factory.begin() as session:
                DeliveryReceiptRepository(session).record(channel_id=self.channel_id,
                    provider_message_id="provider-test-id", status="read")
            return self.accepted()
        self.gateway.send_text.side_effect = send
        self.assertTrue(await self.worker.run_once())
        with self.factory() as session:
            repo = DeliveryReceiptRepository(session)
            scope = dict(channel_id=self.channel_id, provider_message_id="provider-test-id")
            self.assertEqual({r.status for r in repo.list_receipts(**scope)}, {"accepted", "sent", "read"})
            self.assertEqual(repo.get_outbox_status(channel_id=self.channel_id, outbox_id=row_id), "read")
        self.assertFalse(await self.worker.run_once())

    async def test_interactive_menu_preserves_option_ids(self):
        row_id = self.enqueue(options=[{"id": "unique_menu_1", "title": "Odaberi"}])
        self.gateway.send_menu.return_value = self.accepted()
        self.assertTrue(await self.worker.run_once())
        kwargs = self.gateway.send_menu.await_args.kwargs
        self.assertEqual(kwargs["options"][0].id, "unique_menu_1")
        self.assertFalse(kwargs["force_text"])
        self.assertEqual(self.row(row_id).status, "sent")

    async def test_confirmation_text_fallback_has_no_numeric_prompt(self):
        from services.postgres.runtime.outbox_worker import OutboxWorker
        row_id = self.enqueue(text="POTVRDI ABC12345", allow_numeric=False,
                              options=[{"id": "confirm_1", "title": "Potvrdi rezervaciju"}])
        worker = OutboxWorker(session_factory=self.factory, gateway=self.gateway,
                              channel_id=self.channel_id, force_text=True)
        self.gateway.send_text.return_value = self.accepted()
        self.assertTrue(await worker.run_once())
        text = self.gateway.send_text.await_args.kwargs["text"]
        self.assertIn("POTVRDI ABC12345", text)
        self.assertNotIn("1. Potvrdi", text)
        self.gateway.send_menu.assert_not_awaited()
        self.assertEqual(self.row(row_id).status, "sent")

    async def test_known_rejection_is_failed(self):
        from integrations.whatsapp.v2.exceptions import MessageRejectedError
        row_id = self.enqueue()
        self.gateway.send_text.side_effect = MessageRejectedError(400)
        self.assertTrue(await self.worker.run_once())
        self.assertEqual(self.row(row_id).status, "failed")
        self.assertEqual(self.row(row_id).last_error_code, "http_400")
        self.assertFalse(await self.worker.run_once())

    async def test_429_retry_disabled_by_default(self):
        from integrations.whatsapp.v2.exceptions import MessageRejectedError
        row_id = self.enqueue()
        self.gateway.send_text.side_effect = MessageRejectedError(429)
        self.assertTrue(await self.worker.run_once())
        self.assertEqual(self.row(row_id).status, "failed")
        self.assertFalse(await self.worker.run_once())

    async def test_opt_in_retry_backoff_and_attempt_limit(self):
        from integrations.whatsapp.v2.exceptions import MessageRejectedError
        from services.postgres.runtime.outbox_worker import OutboxWorker
        row_id = self.enqueue()
        worker = OutboxWorker(session_factory=self.factory, gateway=self.gateway,
                              channel_id=self.channel_id, retry_http_429=True, max_attempts=2)
        self.gateway.send_text.side_effect = MessageRejectedError(429)
        self.assertTrue(await worker.run_once())
        first = self.row(row_id)
        self.assertEqual(first.status, "pending")
        self.assertEqual(first.attempts, 1)
        self.assertGreater(first.available_at, first.updated_at)
        self.assertFalse(await worker.run_once())
        self.shift_time(row_id, "available_at")
        # The explicit opt-in retry must also respect the shared channel circuit.
        self.assertFalse(await worker.run_once())
        from sqlalchemy import func, update
        from models.channel_circuit import ChannelCircuit
        with self.factory.begin() as session:
            session.execute(update(ChannelCircuit).where(ChannelCircuit.channel_id == self.channel_id)
                            .values(blocked_until=func.clock_timestamp() - timedelta(seconds=1)))
        self.assertTrue(await worker.run_once())
        self.assertEqual(self.row(row_id).attempts, 2)
        self.assertEqual(self.row(row_id).status, "failed")
        self.assertFalse(await worker.run_once())

    async def test_ambiguous_delivery_never_automatically_retried(self):
        from integrations.whatsapp.v2.exceptions import MessageDeliveryUnknownError
        row_id = self.enqueue()
        self.gateway.send_text.side_effect = MessageDeliveryUnknownError("Test timeout")
        self.assertTrue(await self.worker.run_once())
        self.assertEqual(self.row(row_id).status, "unknown")
        self.assertFalse(await self.worker.run_once())
        self.gateway.send_text.assert_awaited_once()

    async def test_expired_claim_recovery_and_fencing(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        row_id = self.enqueue()
        claim = self.claim()
        self.assertEqual(claim.id, row_id)
        with self.factory.begin() as session:
            repo = OutboxDispatchRepository(session)
            self.assertFalse(repo.mark_sent(replace(claim, token=uuid4()), "bad-token"))
        self.shift_time(row_id, "lease_expires_at")
        self.assertFalse(await self.worker.run_once())
        self.assertEqual(self.row(row_id).status, "unknown")
        self.assertEqual(self.row(row_id).last_error_code, "lease_expired")
        with self.factory.begin() as session:
            self.assertFalse(OutboxDispatchRepository(session).mark_sent(claim, "late-result"))
        self.gateway.send_text.assert_not_awaited()

    async def test_fifo_and_skip_locked_across_independent_transactions(self):
        from sqlalchemy import text
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        first_id = self.enqueue()
        second_id = self.enqueue()
        other_id = self.enqueue(recipient="+38763987654")
        with self.factory.begin() as first_session:
            first = OutboxDispatchRepository(first_session).claim_next(channel_id=self.channel_id)
            self.assertEqual(first.id, first_id)
            # First transaction is deliberately still open and holds a lock.
            with self.factory.begin() as second_session:
                second_session.execute(text("SET LOCAL statement_timeout = '3s'"))
                repo = OutboxDispatchRepository(second_session)
                other = repo.claim_next(channel_id=self.channel_id)
                self.assertEqual(other.id, other_id)
                self.assertIsNone(repo.claim_next(channel_id=self.channel_id))
        with self.factory.begin() as session:
            repo = OutboxDispatchRepository(session)
            self.assertIsNone(repo.claim_next(channel_id=self.channel_id))
            self.assertTrue(repo.mark_sent(first, "first-id"))
            self.assertTrue(repo.mark_sent(other, "other-id"))
        next_claim = self.claim()
        self.assertEqual(next_claim.id, second_id)

    async def test_backoff_preserves_recipient_order(self):
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        first_id = self.enqueue()
        self.enqueue()
        other_id = self.enqueue(recipient="+38763987654")
        first = self.claim()
        self.assertEqual(first.id, first_id)
        with self.factory.begin() as session:
            repo = OutboxDispatchRepository(session)
            self.assertTrue(repo.schedule_retry(first, delay_seconds=60, error_code="http_429"))
            self.assertEqual(repo.claim_next(channel_id=self.channel_id).id, other_id)
            self.assertIsNone(repo.claim_next(channel_id=self.channel_id))
        self.shift_time(first_id, "available_at")
        self.assertEqual(self.claim().id, first_id)

    async def test_commit_failure_after_send_recovers_without_resend(self):
        row_id = self.enqueue()
        self.gateway.send_text.return_value = self.accepted()
        with patch.object(self.worker, "_finish", side_effect=RuntimeError("DB unavailable")):
            with self.assertRaises(RuntimeError):
                await self.worker.run_once()
        self.assertEqual(self.row(row_id).status, "sending")
        self.shift_time(row_id, "lease_expires_at")
        self.assertFalse(await self.worker.run_once())
        self.assertEqual(self.row(row_id).status, "unknown")
        self.gateway.send_text.assert_awaited_once()

    async def test_local_timeout_is_unknown(self):
        import asyncio
        from services.postgres.runtime.outbox_worker import OutboxWorker
        row_id = self.enqueue()
        worker = OutboxWorker(session_factory=self.factory, gateway=self.gateway,
                              channel_id=self.channel_id, send_timeout=0.5)

        async def slow(**kwargs):
            await asyncio.sleep(1)
            return self.accepted()

        self.gateway.send_text.side_effect = slow
        self.assertTrue(await worker.run_once())
        self.assertEqual(self.row(row_id).status, "unknown")
        self.assertFalse(await worker.run_once())
        self.gateway.send_text.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
