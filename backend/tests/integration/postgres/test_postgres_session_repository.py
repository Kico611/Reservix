import os
import unittest

from datetime import datetime, timedelta, timezone
from uuid import uuid4


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestSessionRepository(unittest.TestCase):

    def test_session_repository(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            ChannelRepository,
            SessionRepository,
        )

        with SessionLocal() as session:
            try:
                self.assertEqual(
                    session.execute(
                        text("SELECT current_database()")
                    ).scalar_one(),
                    "reservix_dev"
                )

                tenant_repo = TenantRepository(session)
                salon_repo = SalonRepository(session)
                channel_repo = ChannelRepository(session)
                session_repo = SessionRepository(session)

                tenant = tenant_repo.create(
                    name="Session Business"
                )

                def create_salon(name):
                    return salon_repo.create(
                        tenant_id=tenant.id,
                        name=name,
                        city="Mostar",
                        country="BA",
                        currency="BAM",
                        timezone="Europe/Sarajevo"
                    )

                salon_a = create_salon("Salon A")
                salon_b = create_salon("Salon B")

                def create_channel(name, provider_id, phone):

                    return channel_repo.create(
                        name=name,
                        provider="whapi",
                        provider_channel_id=provider_id,
                        phone_number=phone,
                        credential_ref="test-secret",
                        channel_type="shared",
                        status="active"
                    )

                channel_a = create_channel(
                    "Channel A",
                    "session-repository-a",
                    "+38763000001"
                )

                channel_b = create_channel(
                    "Channel B",
                    "session-repository-b",
                    "+38763000002"
                )

                channel_repo.link_salon(
                    tenant_id=tenant.id,
                    salon_id=salon_a.id,
                    channel_id=channel_a.id
                )

                channel_repo.link_salon(
                    tenant_id=tenant.id,
                    salon_id=salon_b.id,
                    channel_id=channel_b.id
                )

                channel_id = channel_a.id
                sender = "123456789@lid"

                scope = {
                    "channel_id": channel_id,
                    "sender_type": "lid",
                    "sender": sender
                }

                # Sesija ne postoji
                self.assertIsNone(
                    session_repo.get_active(**scope)
                )

                # Kreiranje nove sesije
                conversation = (
                    session_repo.get_or_create(**scope)
                )

                conversation_id = conversation.id

                self.assertEqual(
                    conversation.state,
                    "idle"
                )

                self.assertEqual(
                    conversation.context,
                    {}
                )

                self.assertIsNone(
                    conversation.salon_id
                )

                # Ponovljeni poziv ne kreira novi zapis
                existing = session_repo.get_or_create(
                    **scope
                )

                self.assertEqual(
                    existing.id,
                    conversation_id
                )

                # Spremanje stanja razgovora
                session_repo.save(
                    **scope,
                    state="select_service",
                    context={
                        "selected_salon": str(salon_a.id)
                    },
                    salon_id=salon_a.id
                )

                result = session_repo.get_active(
                    **scope
                )

                self.assertEqual(
                    result.state,
                    "select_service"
                )

                self.assertEqual(
                    result.salon_id,
                    salon_a.id
                )

                self.assertEqual(
                    result.context["selected_salon"],
                    str(salon_a.id)
                )

                # Isti korisnik na drugom kanalu
                second = session_repo.get_or_create(
                    channel_b.id,
                    "lid",
                    sender
                )

                second_id = second.id

                self.assertNotEqual(
                    conversation_id,
                    second_id
                )

                self.assertEqual(
                    second.state,
                    "idle"
                )

                # Izolacija sesija izmedju kanala
                self.assertEqual(
                    session_repo.get_active(
                        **scope
                    ).state,
                    "select_service"
                )

                # Salon koji nije povezan s kanalom
                with self.assertRaises(ValueError):

                    session_repo.save(
                        **scope,
                        state="select_service",
                        context={},
                        salon_id=salon_b.id
                    )

                # Neispravan JSON kontekst
                with self.assertRaises(ValueError):

                    session_repo.save(
                        **scope,
                        state="select_employee",
                        context={
                            "invalid_uuid": uuid4()
                        },
                        salon_id=salon_a.id
                    )

                # Spremanje novog konteksta
                session_repo.save(
                    **scope,
                    state="select_appointment",
                    context={
                        "service_id": "test-service",
                        "employee_id": "test-employee",
                        "options": {
                            1: "09:00",
                            2: "09:30"
                        }
                    },
                    salon_id=salon_a.id
                )

                result = session_repo.get_active(
                    **scope
                )

                self.assertEqual(
                    result.context["options"]["1"],
                    "09:00"
                )

                # Istek sesije
                result.expires_at = (
                    datetime.now(timezone.utc)
                    - timedelta(minutes=1)
                )

                session.flush()

                self.assertIsNone(
                    session_repo.get_active(**scope)
                )

                # Isteklu sesiju nije moguce spremiti
                with self.assertRaises(ValueError):

                    session_repo.save(
                        **scope,
                        state="select_service",
                        context={}
                    )

                # Nova poruka resetira istekli razgovor
                reset = session_repo.get_or_create(
                    **scope
                )

                self.assertEqual(
                    reset.id,
                    conversation_id
                )

                self.assertEqual(
                    reset.state,
                    "idle"
                )

                self.assertEqual(
                    reset.context,
                    {}
                )

                self.assertIsNone(
                    reset.salon_id
                )

                self.assertGreater(
                    reset.expires_at,
                    datetime.now(timezone.utc)
                )

                # Rucno resetiranje razgovora
                session_repo.save(
                    **scope,
                    state="select_employee",
                    context={
                        "service_id": "test"
                    },
                    salon_id=salon_a.id
                )

                reset = session_repo.reset(
                    **scope
                )

                self.assertEqual(
                    reset.state,
                    "idle"
                )

                self.assertEqual(
                    reset.context,
                    {}
                )

                self.assertIsNone(
                    reset.salon_id
                )

                # Deaktiviranje odabranog salona
                session_repo.save(
                    **scope,
                    state="select_service",
                    context={"test": True},
                    salon_id=salon_a.id
                )

                salon_repo.set_active(
                    tenant.id,
                    salon_a.id,
                    False
                )

                self.assertIsNone(
                    session_repo.get_active(**scope)
                )

                reset = session_repo.get_or_create(
                    **scope
                )

                self.assertEqual(
                    reset.state,
                    "idle"
                )

                self.assertIsNone(
                    reset.salon_id
                )

                # Podrska za telefonski identitet
                phone_session = (
                    session_repo.get_or_create(
                        channel_id,
                        "phone",
                        "+38763123456"
                    )
                )

                self.assertEqual(
                    phone_session.sender_type,
                    "phone"
                )

                # Podrska za BSUID
                bsuid_session = (
                    session_repo.get_or_create(
                        channel_id,
                        "bsuid",
                        "test-bsuid-123"
                    )
                )

                self.assertEqual(
                    bsuid_session.sender_type,
                    "bsuid"
                )

                # Neispravan tip identiteta
                with self.assertRaises(ValueError):

                    session_repo.get_or_create(
                        channel_id,
                        "invalid",
                        "test"
                    )

                # Brisanje isteklih sesija
                second.expires_at = (
                    datetime.now(timezone.utc)
                    - timedelta(minutes=1)
                )

                session.flush()

                deleted = session_repo.delete_expired()

                self.assertGreaterEqual(
                    deleted,
                    1
                )

                from models import ConversationSession

                self.assertIsNone(
                    session.get(
                        ConversationSession,
                        second_id
                    )
                )

                self.assertIsNotNone(
                    session_repo.get_active(**scope)
                )

                # Deaktivirani kanal
                channel_repo.set_status(
                    channel_id,
                    "inactive"
                )

                self.assertIsNone(
                    session_repo.get_active(**scope)
                )

                with self.assertRaises(ValueError):
                    session_repo.get_or_create(**scope)

            finally:
                session.rollback()

        # Repository nije samostalno napravio commit
        with SessionLocal() as session:

            from models import ConversationSession

            self.assertIsNone(
                session.get(
                    ConversationSession,
                    conversation_id
                )
            )


if __name__ == "__main__":
    unittest.main()