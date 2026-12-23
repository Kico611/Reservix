import os
import unittest

from datetime import datetime, timedelta, timezone
from uuid import uuid4


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestSalonPreferenceRepository(unittest.TestCase):

    def setUp(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            ChannelRepository,
            SessionRepository,
            SalonPreferenceRepository,
        )

        self.session = SessionLocal()

        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)

        self.assertEqual(
            self.session.execute(
                text("SELECT current_database()")
            ).scalar_one(),
            "reservix_dev"
        )

        self.tenant_repo = TenantRepository(
            self.session
        )

        self.salon_repo = SalonRepository(
            self.session
        )

        self.channel_repo = ChannelRepository(
            self.session
        )

        self.session_repo = SessionRepository(
            self.session
        )

        self.repository = SalonPreferenceRepository(
            self.session
        )

        self.tenant_a = self.tenant_repo.create(
            name="Preference Business A"
        )

        self.tenant_b = self.tenant_repo.create(
            name="Preference Business B"
        )

        self.salon_a = self.create_salon(
            self.tenant_a.id,
            "Salon A"
        )

        self.salon_b = self.create_salon(
            self.tenant_b.id,
            "Salon B"
        )

        self.salon_c = self.create_salon(
            self.tenant_b.id,
            "Salon C"
        )

        self.channel_a = self.create_channel(
            name="Shared Channel A",
            phone_number="+38763000001"
        )

        self.channel_b = self.create_channel(
            name="Shared Channel B",
            phone_number="+38763000002"
        )

        self.dedicated_channel = self.create_channel(
            name="Dedicated Channel",
            phone_number="+38763000003",
            channel_type="dedicated"
        )

        self.link(
            self.channel_a,
            self.salon_a
        )

        self.link(
            self.channel_a,
            self.salon_b
        )

        self.link(
            self.channel_b,
            self.salon_a
        )

        self.link(
            self.dedicated_channel,
            self.salon_a
        )

        self.scope = {
            "channel_id": self.channel_a.id,
            "sender_type": "lid",
            "sender": "123456789@lid"
        }

    def create_salon(self, tenant_id, name):

        return self.salon_repo.create(
            tenant_id=tenant_id,
            name=name,
            city="Mostar",
            country="BA",
            currency="BAM",
            timezone="Europe/Sarajevo"
        )

    def create_channel(
        self,
        name,
        phone_number,
        channel_type="shared"
    ):

        return self.channel_repo.create(
            name=name,
            provider="whapi",
            provider_channel_id=(
                f"preference-test-{uuid4()}"
            ),
            phone_number=phone_number,
            credential_ref="test-secret",
            channel_type=channel_type,
            status="active"
        )

    def link(self, channel, salon):

        self.channel_repo.link_salon(
            tenant_id=salon.tenant_id,
            salon_id=salon.id,
            channel_id=channel.id
        )

    def remember(self, salon_id):

        return self.repository.set_preference(
            **self.scope,
            salon_id=salon_id
        )

    def preferred_salon(self):

        return self.repository.get_preferred_salon(
            **self.scope
        )

    def test_first_selection_and_change(self):

        from sqlalchemy import select, func

        from models import CustomerSalonPreference

        # Korisnik jos nije odabrao salon
        self.assertIsNone(
            self.preferred_salon()
        )

        # Prvi odabir
        first = self.remember(
            self.salon_a.id
        )

        created_at = first.created_at

        self.assertEqual(
            first.salon_id,
            self.salon_a.id
        )

        self.assertEqual(
            self.preferred_salon().id,
            self.salon_a.id
        )

        # Korisnik mijenja salon
        second = self.remember(
            self.salon_b.id
        )

        self.assertEqual(
            second.salon_id,
            self.salon_b.id
        )

        self.assertEqual(
            second.created_at,
            created_at
        )

        self.assertEqual(
            self.preferred_salon().id,
            self.salon_b.id
        )

        # Postoji samo jedan zapis
        count = self.session.scalar(
            select(func.count())
            .select_from(CustomerSalonPreference)
            .where(
                CustomerSalonPreference.channel_id
                == self.channel_a.id,
                CustomerSalonPreference.sender_type
                == self.scope["sender_type"],
                CustomerSalonPreference.sender
                == self.scope["sender"]
            )
        )

        self.assertEqual(count, 1)

        # Brisanje preferencije
        self.assertTrue(
            self.repository.clear_preference(
                **self.scope
            )
        )

        self.assertIsNone(
            self.preferred_salon()
        )

        self.assertFalse(
            self.repository.clear_preference(
                **self.scope
            )
        )

    def test_preference_survives_session_expiration(self):

        from models import ConversationSession

        self.remember(
            self.salon_a.id
        )

        conversation = (
            self.session_repo.get_or_create(
                **self.scope
            )
        )

        conversation_id = conversation.id

        self.session_repo.save(
            **self.scope,
            state="select_service",
            context={
                "selected_salon": str(
                    self.salon_a.id
                )
            },
            salon_id=self.salon_a.id
        )

        # Simulacija isteka sesije
        conversation.expires_at = (
            datetime.now(timezone.utc)
            - timedelta(minutes=1)
        )

        self.session.flush()

        self.assertIsNone(
            self.session_repo.get_active(
                **self.scope
            )
        )

        # Sesija je istekla, ali salon je zapamcen
        self.assertEqual(
            self.preferred_salon().id,
            self.salon_a.id
        )

        # Simulacija fizickog brisanja
        # istekle sesije iz baze
        self.session.delete(conversation)
        self.session.flush()

        self.assertIsNone(
            self.session.get(
                ConversationSession,
                conversation_id
            )
        )

        # Preferencija i dalje postoji
        self.assertEqual(
            self.preferred_salon().id,
            self.salon_a.id
        )

        # Nova sesija ne gubi prethodni odabir
        new_session = (
            self.session_repo.get_or_create(
                **self.scope
            )
        )

        self.assertNotEqual(
            new_session.id,
            conversation_id
        )

        self.assertEqual(
            new_session.state,
            "idle"
        )

        self.assertEqual(
            self.preferred_salon().id,
            self.salon_a.id
        )

    def test_channel_and_sender_isolation(self):

        self.remember(
            self.salon_b.id
        )

        other_channel_scope = {
            **self.scope,
            "channel_id": self.channel_b.id
        }

        # Isti korisnik na drugom kanalu
        self.assertIsNone(
            self.repository.get_preferred_salon(
                **other_channel_scope
            )
        )

        self.repository.set_preference(
            **other_channel_scope,
            salon_id=self.salon_a.id
        )

        self.assertEqual(
            self.repository.get_preferred_salon(
                **other_channel_scope
            ).id,
            self.salon_a.id
        )

        self.assertEqual(
            self.preferred_salon().id,
            self.salon_b.id
        )

        # Drugi korisnik na istom kanalu
        other_sender_scope = {
            **self.scope,
            "sender": "987654321@lid"
        }

        self.assertIsNone(
            self.repository.get_preferred_salon(
                **other_sender_scope
            )
        )

        # Telefonski identitet
        phone_scope = {
            **self.scope,
            "sender_type": "phone",
            "sender": "+38763123456"
        }

        self.repository.set_preference(
            **phone_scope,
            salon_id=self.salon_a.id
        )

        self.assertEqual(
            self.repository.get_preferred_salon(
                **phone_scope
            ).id,
            self.salon_a.id
        )

        # BSUID identitet
        bsuid_scope = {
            **self.scope,
            "sender_type": "bsuid",
            "sender": "test-bsuid"
        }

        self.repository.set_preference(
            **bsuid_scope,
            salon_id=self.salon_b.id
        )

        self.assertEqual(
            self.repository.get_preferred_salon(
                **bsuid_scope
            ).id,
            self.salon_b.id
        )

    def test_unavailable_salon_is_not_returned(self):

        self.remember(
            self.salon_a.id
        )

        # Deaktiviranje salona
        self.salon_repo.set_active(
            self.tenant_a.id,
            self.salon_a.id,
            False
        )

        self.assertIsNone(
            self.preferred_salon()
        )

        # Ponovno aktiviranje
        self.salon_repo.set_active(
            self.tenant_a.id,
            self.salon_a.id,
            True
        )

        self.assertEqual(
            self.preferred_salon().id,
            self.salon_a.id
        )

        # Suspendiranje tenanta
        self.tenant_repo.update_status(
            self.tenant_a.id,
            "suspended"
        )

        self.assertIsNone(
            self.preferred_salon()
        )

        self.tenant_repo.update_status(
            self.tenant_a.id,
            "active"
        )

        # Uklanjanje salona s WhatsApp kanala
        self.channel_repo.unlink_salon(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            channel_id=self.channel_a.id
        )

        self.assertIsNone(
            self.preferred_salon()
        )

        # Korisnik bira drugi dostupan salon
        self.remember(
            self.salon_b.id
        )

        self.assertEqual(
            self.preferred_salon().id,
            self.salon_b.id
        )

        # Deaktiviranje cijelog kanala
        self.channel_repo.set_status(
            self.channel_a.id,
            "inactive"
        )

        self.assertIsNone(
            self.preferred_salon()
        )

    def test_invalid_preferences_are_rejected(self):

        # Salon nije povezan s kanalom
        with self.assertRaises(ValueError):

            self.remember(
                self.salon_c.id
            )

        # Dedicated kanal ne treba preferenciju
        with self.assertRaises(ValueError):

            self.repository.set_preference(
                channel_id=self.dedicated_channel.id,
                sender_type="lid",
                sender="123456789@lid",
                salon_id=self.salon_a.id
            )

        # Neispravan identitet
        with self.assertRaises(ValueError):

            self.repository.set_preference(
                channel_id=self.channel_a.id,
                sender_type="invalid",
                sender="test",
                salon_id=self.salon_a.id
            )

        with self.assertRaises(ValueError):

            self.repository.set_preference(
                channel_id=self.channel_a.id,
                sender_type="phone",
                sender="invalid-phone",
                salon_id=self.salon_a.id
            )

        self.assertIsNone(
            self.preferred_salon()
        )


if __name__ == "__main__":
    unittest.main()