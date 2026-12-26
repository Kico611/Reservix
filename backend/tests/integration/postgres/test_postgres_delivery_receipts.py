import os
import unittest
from datetime import datetime, timezone
from uuid import uuid4


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL integration tests are disabled")
class TestPostgresDeliveryReceipts(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        from repositories.postgres import ChannelRepository
        from repositories.postgres.delivery_receipt_repository import DeliveryReceiptRepository
        self.session = SessionLocal()
        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)
        self.assertEqual(self.session.execute(text("SELECT current_database()")).scalar_one(),
                         "reservix_dev")
        channels = ChannelRepository(self.session)
        self.channels = [channels.create(name="Delivery test", provider="whapi",
            provider_channel_id=f"delivery-test-{uuid4()}", phone_number=phone,
            credential_ref="test-secret", channel_type="shared", status="active")
            for phone in ("+38763000001", "+38763000002")]
        self.repo = DeliveryReceiptRepository(self.session)
        self.scope = dict(channel_id=self.channels[0].id, provider_message_id="delivery-test-message")

    def test_duplicate_does_not_overwrite(self):
        at = datetime(2026, 12, 1, tzinfo=timezone.utc)
        for i in range(10):
            self.assertEqual(self.repo.record(**self.scope, status="sent",
                occurred_at=at if i == 0 else None), i == 0)
        rows = self.repo.list_receipts(**self.scope)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].occurred_at, at)
        self.assertIsNotNone(rows[0].observed_at.utcoffset())

    def test_out_of_order(self):
        for status in ("read", "sent", "accepted", "failed", "delivered"):
            self.assertTrue(self.repo.record(**self.scope, status=status))
            self.assertEqual(self.repo.get_status(**self.scope), "read")
        self.assertEqual(len(self.repo.list_receipts(**self.scope)), 5)

    def test_channel_isolation(self):
        self.repo.record(**self.scope, status="read")
        other = {**self.scope, "channel_id": self.channels[1].id}
        self.assertIsNone(self.repo.get_status(**other))
        self.repo.record(**other, status="sent")
        self.assertEqual(self.repo.get_status(**other), "sent")
        self.assertEqual(self.repo.get_status(**self.scope), "read")

    def test_receipt_before_outbox_mapping(self):
        from repositories.postgres.outbox_repository import OutboxRepository
        from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
        self.repo.record(**self.scope, status="delivered")
        msg = OutboxRepository(self.session).enqueue(channel_id=self.scope["channel_id"],
            inbound_message_id=str(uuid4()), recipient_type="phone", recipient_value="+38763123456",
            text="Delivery test", options=[], allow_numeric_selection=False)
        self.assertIsNone(self.repo.get_outbox_status(channel_id=self.scope["channel_id"], outbox_id=msg.id))
        dispatch = OutboxDispatchRepository(self.session)
        claim = dispatch.claim_next(channel_id=self.scope["channel_id"])
        self.assertEqual(claim.id, msg.id)
        self.assertTrue(dispatch.mark_sent(claim, self.scope["provider_message_id"]))
        self.assertEqual(self.repo.get_outbox_status(channel_id=self.scope["channel_id"], outbox_id=msg.id),
                         "delivered")
        self.assertIsNone(self.repo.get_outbox_status(channel_id=self.channels[1].id, outbox_id=msg.id))

    def test_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.session.begin_nested():
                self.repo.record(**self.scope, status="sent")
                raise RuntimeError("rollback")
        self.assertIsNone(self.repo.get_status(**self.scope))
        self.assertTrue(self.repo.record(**self.scope, status="sent"))

    def test_invalid_input(self):
        for invalid in (None, "", "x y", "x" * 256):
            with self.assertRaises(ValueError):
                self.repo.record(**{**self.scope, "provider_message_id": invalid}, status="sent")
        with self.assertRaises(ValueError):
            self.repo.record(**self.scope, status="bogus")
        with self.assertRaises(ValueError):
            self.repo.record(**self.scope, status="sent", occurred_at=datetime(2026, 12, 1))
        self.assertIsNone(self.repo.get_status(**self.scope))

    def test_database_constraints(self):
        from sqlalchemy.exc import IntegrityError
        from models.delivery_receipt import DeliveryReceipt
        for data in ({**self.scope, "status": "bad"},
                     {**self.scope, "channel_id": uuid4(), "status": "sent"}):
            with self.assertRaises(IntegrityError):
                with self.session.begin_nested():
                    self.session.add(DeliveryReceipt(**data))
                    self.session.flush()
