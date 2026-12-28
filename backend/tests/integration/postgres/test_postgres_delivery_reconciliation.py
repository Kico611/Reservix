import os
import unittest
from uuid import uuid4

import httpx


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL integration tests disabled")
class TestPostgresDeliveryReconciliation(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        from repositories.postgres import ChannelRepository
        from repositories.postgres.outbox_repository import OutboxRepository
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        self.factory = SessionLocal
        self.provider_id = f"lookup-{uuid4()}"
        with self.factory.begin() as session:
            self.assertEqual(session.scalar(text("SELECT current_database()")), "reservix_dev")
            channel = ChannelRepository(session).create(name="Lookup test", provider="whapi",
                provider_channel_id=f"lookup-channel-{uuid4()}", phone_number="+38763000001",
                credential_ref="env:RESERVIX_WHATSAPP_TEST", channel_type="dedicated", status="active")
            self.channel_id = channel.id
            row = OutboxRepository(session).enqueue(channel_id=channel.id, inbound_message_id=str(uuid4()),
                recipient_type="phone", recipient_value="+38763123456", text="Test", options=[])
            self.outbox_id = row.id
            dispatch = OutboxDispatchRepository(session)
            claim = dispatch.claim_next(channel_id=channel.id)
            self.assertTrue(dispatch.mark_sent_with_receipts(claim, self.provider_id, "pending"))
        self.addCleanup(self.cleanup_channel)
        self.calls = []

    def cleanup_channel(self):
        from sqlalchemy import delete
        from models import WhatsAppChannel
        from models.delivery_receipt import DeliveryReceipt
        from models.outbound_message import OutboundMessage
        with self.factory.begin() as session:
            for model in (DeliveryReceipt, OutboundMessage):
                session.execute(delete(model).where(model.channel_id == self.channel_id))
            session.execute(delete(WhatsAppChannel).where(WhatsAppChannel.id == self.channel_id))

    def service(self, *, status="delivered", code=200):
        from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
        from services.postgres.messaging.delivery_reconciliation import DeliveryReconciliation
        def handler(request):
            self.calls.append(request.method)
            return httpx.Response(code, json={"id": self.provider_id, "from_me": True, "status": status})
        client = httpx.Client(transport=httpx.MockTransport(handler))
        self.addCleanup(client.close)
        return DeliveryReconciliation(session_factory=self.factory, client=client,
            credential_resolver=EnvironmentCredentialResolver({"RESERVIX_WHATSAPP_TEST": "fake-token"}))

    def test_lookup_and_duplicate(self):
        from models.outbound_message import OutboundMessage
        svc = self.service()
        scope = dict(channel_id=self.channel_id, outbox_id=self.outbox_id)
        self.assertEqual(svc.preview(**scope), ("sent", "accepted"))
        self.assertEqual(self.calls, [])
        result = svc.reconcile(**scope)
        self.assertEqual(result.effective_status, "delivered")
        self.assertTrue(result.inserted)
        self.assertFalse(svc.reconcile(**scope).inserted)
        self.assertEqual(self.calls, ["GET", "GET"])
        with self.factory() as session:
            row = session.get(OutboundMessage, self.outbox_id)
            self.assertEqual((row.status, row.attempts), ("sent", 1))

    def test_no_downgrade(self):
        scope = dict(channel_id=self.channel_id, outbox_id=self.outbox_id)
        self.assertEqual(self.service(status="read").reconcile(**scope).effective_status, "read")
        self.assertEqual(self.service(status="sent").reconcile(**scope).effective_status, "read")

    def test_channel_isolation_and_missing_id(self):
        from sqlalchemy import update
        from models.outbound_message import OutboundMessage
        from integrations.whatsapp.v2.whapi_message_lookup import MessageLookupError
        svc = self.service()
        with self.assertRaisesRegex(MessageLookupError, "outbox_not_found"):
            svc.reconcile(channel_id=uuid4(), outbox_id=self.outbox_id)
        with self.factory.begin() as session:
            session.execute(update(OutboundMessage).where(OutboundMessage.id == self.outbox_id)
                .values(status="unknown", sent_at=None, provider_outbound_message_id=None))
        with self.assertRaisesRegex(MessageLookupError, "no_provider_id"):
            svc.reconcile(channel_id=self.channel_id, outbox_id=self.outbox_id)
        self.assertEqual(self.calls, [])

    def test_http_404_does_not_mark_failed(self):
        from integrations.whatsapp.v2.whapi_message_lookup import MessageLookupError
        svc = self.service(code=404)
        scope = dict(channel_id=self.channel_id, outbox_id=self.outbox_id)
        with self.assertRaisesRegex(MessageLookupError, "lookup_http_404"):
            svc.reconcile(**scope)
        self.assertEqual(svc.preview(**scope), ("sent", "accepted"))
