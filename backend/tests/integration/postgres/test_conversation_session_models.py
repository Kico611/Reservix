import os
import unittest

from datetime import datetime, timedelta, timezone


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestConversationSessionModels(unittest.TestCase):

    def test_conversation_session_constraints(self):
        from sqlalchemy import select
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from models import (
            Tenant,
            Salon,
            WhatsAppChannel,
            SalonChannel,
            ConversationSession,
        )

        with SessionLocal() as session:
            try:
                tenant = Tenant(
                    name="Conversation Test Business"
                )

                session.add(tenant)
                session.flush()

                salon = Salon(
                    tenant_id=tenant.id,
                    name="Test Salon",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                channel_a = WhatsAppChannel(
                    name="Channel A",
                    provider="whapi",
                    provider_channel_id="session-test-a",
                    phone_number="+38763000001",
                    credential_ref="test-secret-a",
                    channel_type="shared",
                    status="active"
                )

                channel_b = WhatsAppChannel(
                    name="Channel B",
                    provider="whapi",
                    provider_channel_id="session-test-b",
                    phone_number="+38763000002",
                    credential_ref="test-secret-b",
                    channel_type="shared",
                    status="active"
                )

                session.add_all([
                    salon,
                    channel_a,
                    channel_b
                ])

                session.flush()

                session.add(
                    SalonChannel(
                        channel_id=channel_a.id,
                        salon_id=salon.id,
                        channel_type="shared"
                    )
                )

                session.flush()

                expires_at = (
                    datetime.now(timezone.utc)
                    + timedelta(minutes=10)
                )

                # Isti korisnik na dva razlicita kanala
                conversation_a = ConversationSession(
                    channel_id=channel_a.id,
                    salon_id=salon.id,
                    sender_type="lid",
                    sender="123456789@lid",
                    state="select_service",
                    context={"step": 2},
                    expires_at=expires_at
                )

                conversation_b = ConversationSession(
                    channel_id=channel_b.id,
                    sender_type="lid",
                    sender="123456789@lid",
                    state="select_salon",
                    context={},
                    expires_at=expires_at
                )

                session.add_all([
                    conversation_a,
                    conversation_b
                ])

                session.flush()

                self.assertNotEqual(
                    conversation_a.id,
                    conversation_b.id
                )

                self.assertIsNone(
                    conversation_b.salon_id
                )

                self.assertNotEqual(
                    conversation_a.state,
                    conversation_b.state
                )

                # Azuriranje konteksta sesije
                conversation_a.context = {
                    **conversation_a.context,
                    "service_id": "test-service"
                }

                session.flush()
                session.expire(conversation_a, ["context"])

                self.assertEqual(
                    conversation_a.context["service_id"],
                    "test-service"
                )

                self.assertEqual(
                    conversation_b.context,
                    {}
                )

                invalid_records = [
                    (
                        "Duplicate session",
                        ConversationSession(
                            channel_id=channel_a.id,
                            sender_type="lid",
                            sender="123456789@lid",
                            expires_at=expires_at
                        )
                    ),
                    (
                        "Invalid sender type",
                        ConversationSession(
                            channel_id=channel_a.id,
                            sender_type="invalid",
                            sender="test",
                            expires_at=expires_at
                        )
                    ),
                    (
                        "Empty sender",
                        ConversationSession(
                            channel_id=channel_a.id,
                            sender_type="lid",
                            sender="   ",
                            expires_at=expires_at
                        )
                    ),
                    (
                        "Salon not linked to channel",
                        ConversationSession(
                            channel_id=channel_b.id,
                            salon_id=salon.id,
                            sender_type="lid",
                            sender="987654321@lid",
                            expires_at=expires_at
                        )
                    ),
                    (
                        "Invalid JSON context",
                        ConversationSession(
                            channel_id=channel_a.id,
                            sender_type="lid",
                            sender="555555555@lid",
                            context=["invalid"],
                            expires_at=expires_at
                        )
                    ),
                ]

                for label, record in invalid_records:
                    with self.subTest(label=label):
                        with self.assertRaises(IntegrityError):
                            with session.begin_nested():
                                session.add(record)
                                session.flush()

                # Provjera isteka sesije
                conversation_a.expires_at = (
                    datetime.now(timezone.utc)
                    - timedelta(minutes=1)
                )

                session.flush()

                expired_ids = session.scalars(
                    select(ConversationSession.id)
                    .where(
                        ConversationSession.expires_at
                        <= datetime.now(timezone.utc)
                    )
                ).all()

                self.assertIn(
                    conversation_a.id,
                    expired_ids
                )

                self.assertNotIn(
                    conversation_b.id,
                    expired_ids
                )

            finally:
                session.rollback()


if __name__ == "__main__":
    unittest.main()