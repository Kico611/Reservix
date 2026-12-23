import os
import unittest


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestChannelModels(unittest.TestCase):

    def test_channel_constraints(self):
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from models import (
            Tenant,
            Salon,
            WhatsAppChannel,
            SalonChannel,
        )

        with SessionLocal() as session:
            try:
                tenant_a = Tenant(name="Business A")
                tenant_b = Tenant(name="Business B")

                salon_a = Salon(
                    tenant=tenant_a,
                    name="Salon A",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                salon_b = Salon(
                    tenant=tenant_b,
                    name="Salon B",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                shared = WhatsAppChannel(
                    name="Shared channel",
                    provider="whapi",
                    provider_channel_id="test-shared",
                    phone_number="+38700000001",
                    credential_ref="test-shared-secret",
                    channel_type="shared",
                    status="active"
                )

                dedicated = WhatsAppChannel(
                    name="Dedicated channel",
                    provider="whapi",
                    provider_channel_id="test-dedicated",
                    phone_number="+38700000002",
                    credential_ref="test-dedicated-secret",
                    channel_type="dedicated",
                    status="active"
                )

                session.add_all([
                    tenant_a,
                    tenant_b,
                    salon_a,
                    salon_b,
                    shared,
                    dedicated
                ])

                session.flush()

                # Shared kanal s dva razlicita salona
                shared_a = SalonChannel(
                    channel_id=shared.id,
                    salon_id=salon_a.id,
                    channel_type="shared"
                )

                shared_b = SalonChannel(
                    channel_id=shared.id,
                    salon_id=salon_b.id,
                    channel_type="shared"
                )

                # Dedicated kanal s jednim salonom
                dedicated_a = SalonChannel(
                    channel_id=dedicated.id,
                    salon_id=salon_a.id,
                    channel_type="dedicated"
                )

                session.add_all([
                    shared_a,
                    shared_b,
                    dedicated_a
                ])

                session.flush()

                self.assertTrue(shared_a.is_active)
                self.assertTrue(shared_b.is_active)
                self.assertTrue(dedicated_a.is_active)

                # Dedicated kanal ne smije imati
                # drugi aktivni salon
                with self.assertRaises(IntegrityError):
                    with session.begin_nested():
                        invalid = SalonChannel(
                            channel_id=dedicated.id,
                            salon_id=salon_b.id,
                            channel_type="dedicated"
                        )

                        session.add(invalid)
                        session.flush()

                # Nije moguce zaobici ogranicenje
                # navođenjem pogresnog tipa kanala
                with self.assertRaises(IntegrityError):
                    with session.begin_nested():
                        invalid = SalonChannel(
                            channel_id=dedicated.id,
                            salon_id=salon_b.id,
                            channel_type="shared"
                        )

                        session.add(invalid)
                        session.flush()

                # Premjestanje dedicated kanala
                dedicated_a.is_active = False
                session.flush()

                dedicated_b = SalonChannel(
                    channel_id=dedicated.id,
                    salon_id=salon_b.id,
                    channel_type="dedicated"
                )

                session.add(dedicated_b)
                session.flush()

                self.assertFalse(dedicated_a.is_active)
                self.assertTrue(dedicated_b.is_active)

            finally:
                session.rollback()


if __name__ == "__main__":
    unittest.main()