import os
import unittest


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestChannelRepository(unittest.TestCase):

    def test_channel_repository(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            ChannelRepository,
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

                tenant_a = tenant_repo.create(
                    name="Business A"
                )

                tenant_b = tenant_repo.create(
                    name="Business B"
                )

                def create_salon(tenant_id, name):
                    return salon_repo.create(
                        tenant_id=tenant_id,
                        name=name,
                        city="Mostar",
                        country="BA",
                        currency="BAM",
                        timezone="Europe/Sarajevo"
                    )

                salon_a = create_salon(
                    tenant_a.id,
                    "Salon A"
                )

                salon_b = create_salon(
                    tenant_b.id,
                    "Salon B"
                )

                salon_c = create_salon(
                    tenant_a.id,
                    "Salon C"
                )

                def create_channel(
                    name,
                    provider_id,
                    phone,
                    channel_type
                ):
                    return channel_repo.create(
                        name=name,
                        provider="whapi",
                        provider_channel_id=provider_id,
                        phone_number=phone,
                        credential_ref="test-secret-ref",
                        channel_type=channel_type,
                        status="active"
                    )

                shared_a = create_channel(
                    "Shared A",
                    "repository-shared-a",
                    "+38763000001",
                    "shared"
                )

                shared_b = create_channel(
                    "Shared B",
                    "repository-shared-b",
                    "+38763000002",
                    "shared"
                )

                dedicated = create_channel(
                    "Dedicated",
                    "repository-dedicated",
                    "+38763000003",
                    "dedicated"
                )

                channel_id = shared_a.id

                # Dohvacanje kanala prema provider ID-u
                result = channel_repo.get_by_provider_id(
                    "WHAPI",
                    "repository-shared-a"
                )

                self.assertEqual(
                    result.id,
                    shared_a.id
                )

                self.assertIsNone(
                    channel_repo.get_by_provider_id(
                        "meta",
                        "repository-shared-a"
                    )
                )

                # Shared kanal s dva razlicita tenanta
                channel_repo.link_salon(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    channel_id=shared_a.id
                )

                channel_repo.link_salon(
                    tenant_id=tenant_b.id,
                    salon_id=salon_b.id,
                    channel_id=shared_a.id
                )

                # Druga grupa salona
                channel_repo.link_salon(
                    tenant_id=tenant_a.id,
                    salon_id=salon_c.id,
                    channel_id=shared_b.id
                )

                salons = channel_repo.get_active_salons(
                    shared_a.id
                )

                self.assertEqual(
                    {salon.id for salon in salons},
                    {salon_a.id, salon_b.id}
                )

                salons = channel_repo.get_active_salons(
                    shared_b.id
                )

                self.assertEqual(
                    [salon.id for salon in salons],
                    [salon_c.id]
                )

                # Ponovno povezivanje iste veze
                channel_repo.link_salon(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    channel_id=shared_a.id
                )

                self.assertEqual(
                    len(
                        channel_repo.get_active_salons(
                            shared_a.id
                        )
                    ),
                    2
                )

                # Dedicated kanal
                channel_repo.link_salon(
                    tenant_id=tenant_a.id,
                    salon_id=salon_c.id,
                    channel_id=dedicated.id
                )

                with self.assertRaises(ValueError):
                    channel_repo.link_salon(
                        tenant_id=tenant_b.id,
                        salon_id=salon_b.id,
                        channel_id=dedicated.id
                    )

                # Izolacija poslovnih subjekata
                with self.assertRaises(ValueError):
                    channel_repo.link_salon(
                        tenant_id=tenant_a.id,
                        salon_id=salon_b.id,
                        channel_id=shared_b.id
                    )

                self.assertFalse(
                    channel_repo.unlink_salon(
                        tenant_id=tenant_a.id,
                        salon_id=salon_b.id,
                        channel_id=shared_a.id
                    )
                )

                self.assertEqual(
                    channel_repo.list_by_salon(
                        tenant_a.id,
                        salon_b.id
                    ),
                    []
                )

                # Salon povezan s vise kanala
                channels = channel_repo.list_by_salon(
                    tenant_a.id,
                    salon_c.id
                )

                self.assertEqual(
                    {channel.id for channel in channels},
                    {shared_b.id, dedicated.id}
                )

                # Deaktiviranje veze
                self.assertTrue(
                    channel_repo.unlink_salon(
                        tenant_id=tenant_b.id,
                        salon_id=salon_b.id,
                        channel_id=shared_a.id
                    )
                )

                salons = channel_repo.get_active_salons(
                    shared_a.id
                )

                self.assertEqual(
                    [salon.id for salon in salons],
                    [salon_a.id]
                )

                # Neaktivna veza ostaje u bazi
                channels = channel_repo.list_by_salon(
                    tenant_b.id,
                    salon_b.id,
                    active_only=False
                )

                self.assertEqual(
                    [channel.id for channel in channels],
                    [shared_a.id]
                )

                # Ponovno aktiviranje postojece veze
                channel_repo.link_salon(
                    tenant_id=tenant_b.id,
                    salon_id=salon_b.id,
                    channel_id=shared_a.id
                )

                # Deaktiviranje salona
                salon_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    False
                )

                salons = channel_repo.get_active_salons(
                    shared_a.id
                )

                self.assertEqual(
                    [salon.id for salon in salons],
                    [salon_b.id]
                )

                # Suspendiranje poslovnog subjekta
                tenant_repo.update_status(
                    tenant_b.id,
                    "suspended"
                )

                self.assertEqual(
                    channel_repo.get_active_salons(
                        shared_a.id
                    ),
                    []
                )

                # Ponovno aktiviranje
                tenant_repo.update_status(
                    tenant_b.id,
                    "active"
                )

                salon_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    True
                )

                # Deaktiviranje cijelog kanala
                channel_repo.set_status(
                    shared_a.id,
                    "inactive"
                )

                self.assertEqual(
                    channel_repo.get_active_salons(
                        shared_a.id
                    ),
                    []
                )

                self.assertEqual(
                    channel_repo.list_by_salon(
                        tenant_a.id,
                        salon_a.id
                    ),
                    []
                )

                active_ids = {
                    channel.id
                    for channel in channel_repo.list_all()
                }

                self.assertNotIn(
                    shared_a.id,
                    active_ids
                )

                self.assertIn(
                    shared_b.id,
                    active_ids
                )

                # Drugi kanal nastavlja normalno raditi
                salons = channel_repo.get_active_salons(
                    shared_b.id
                )

                self.assertEqual(
                    [salon.id for salon in salons],
                    [salon_c.id]
                )

                # Neispravan status
                with self.assertRaises(ValueError):
                    channel_repo.set_status(
                        shared_a.id,
                        "invalid"
                    )

            finally:
                session.rollback()

        # Repository nije samostalno izvrsio commit
        with SessionLocal() as session:

            channel_repo = ChannelRepository(session)

            self.assertIsNone(
                channel_repo.get_by_id(channel_id)
            )


if __name__ == "__main__":
    unittest.main()