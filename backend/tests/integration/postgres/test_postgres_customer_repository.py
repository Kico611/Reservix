import os
import unittest


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestCustomerRepository(unittest.TestCase):

    def test_customer_repository(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            ChannelRepository,
            CustomerRepository,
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
                customer_repo = CustomerRepository(session)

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

                channel = channel_repo.create(
                    name="Shared Channel",
                    provider="whapi",
                    provider_channel_id="customer-repo-test",
                    phone_number="+38763000001",
                    credential_ref="test-secret",
                    channel_type="shared",
                    status="active"
                )

                other_channel = channel_repo.create(
                    name="Other Channel",
                    provider="whapi",
                    provider_channel_id="customer-repo-other",
                    phone_number="+38763000002",
                    credential_ref="test-secret-other",
                    channel_type="shared",
                    status="active"
                )

                channel_repo.link_salon(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    channel_id=channel.id
                )

                channel_repo.link_salon(
                    tenant_id=tenant_b.id,
                    salon_id=salon_b.id,
                    channel_id=channel.id
                )

                # Novi klijent bez telefonskog broja
                customer_a = customer_repo.create(
                    tenant_id=tenant_a.id,
                    full_name="  Ivan   Maric  "
                )

                self.assertEqual(
                    customer_a.full_name,
                    "Ivan Maric"
                )

                self.assertIsNone(
                    customer_a.phone_number
                )

                # Ista osoba kod drugog poslovnog subjekta
                customer_b = customer_repo.create(
                    tenant_id=tenant_b.id,
                    full_name="Ivan Maric"
                )

                another_customer = customer_repo.create(
                    tenant_id=tenant_a.id,
                    full_name="Petar Juric",
                    phone_number="+38763123456"
                )

                # Dohvacanje prema broju
                result = customer_repo.get_by_phone(
                    tenant_a.id,
                    "+38763123456"
                )

                self.assertEqual(
                    result.id,
                    another_customer.id
                )

                self.assertIsNone(
                    customer_repo.get_by_phone(
                        tenant_b.id,
                        "+38763123456"
                    )
                )

                # Povezivanje LID identiteta
                identity_a = customer_repo.link_identity(
                    tenant_id=tenant_a.id,
                    customer_id=customer_a.id,
                    channel_id=channel.id,
                    identifier_type="lid",
                    identifier_value="123456789@lid",
                    username="ivan.maric"
                )

                # Isti LID kod drugog tenanta
                identity_b = customer_repo.link_identity(
                    tenant_id=tenant_b.id,
                    customer_id=customer_b.id,
                    channel_id=channel.id,
                    identifier_type="lid",
                    identifier_value="123456789@lid"
                )

                self.assertNotEqual(
                    identity_a.id,
                    identity_b.id
                )

                # Dohvacanje ispravnog klijenta
                result = customer_repo.get_by_identity(
                    tenant_id=tenant_a.id,
                    channel_id=channel.id,
                    identifier_type="lid",
                    identifier_value="123456789@lid"
                )

                self.assertEqual(
                    result.id,
                    customer_a.id
                )

                result = customer_repo.get_by_identity(
                    tenant_id=tenant_b.id,
                    channel_id=channel.id,
                    identifier_type="lid",
                    identifier_value="123456789@lid"
                )

                self.assertEqual(
                    result.id,
                    customer_b.id
                )

                # Ponovno povezivanje i promjena usernamea
                updated_identity = customer_repo.link_identity(
                    tenant_id=tenant_a.id,
                    customer_id=customer_a.id,
                    channel_id=channel.id,
                    identifier_type="lid",
                    identifier_value="123456789@lid",
                    username="ivan.new"
                )

                self.assertEqual(
                    updated_identity.id,
                    identity_a.id
                )

                self.assertEqual(
                    updated_identity.username,
                    "ivan.new"
                )

                # Identitet nije moguce prebaciti
                # drugom klijentu
                with self.assertRaises(ValueError):
                    customer_repo.link_identity(
                        tenant_id=tenant_a.id,
                        customer_id=another_customer.id,
                        channel_id=channel.id,
                        identifier_type="lid",
                        identifier_value="123456789@lid"
                    )

                # Sprjecavanje povezivanja
                # klijenta drugog tenanta
                with self.assertRaises(ValueError):
                    customer_repo.link_identity(
                        tenant_id=tenant_b.id,
                        customer_id=customer_a.id,
                        channel_id=channel.id,
                        identifier_type="lid",
                        identifier_value="999999@lid"
                    )

                # Kanal koji nije povezan s tenantom
                with self.assertRaises(ValueError):
                    customer_repo.link_identity(
                        tenant_id=tenant_a.id,
                        customer_id=customer_a.id,
                        channel_id=other_channel.id,
                        identifier_type="lid",
                        identifier_value="123456789@lid"
                    )

                self.assertIsNone(
                    customer_repo.get_by_identity(
                        tenant_id=tenant_a.id,
                        channel_id=other_channel.id,
                        identifier_type="lid",
                        identifier_value="123456789@lid"
                    )
                )

                # Dodatni pouzdano povezani identitet
                customer_repo.link_identity(
                    tenant_id=tenant_a.id,
                    customer_id=customer_a.id,
                    channel_id=channel.id,
                    identifier_type="phone",
                    identifier_value="+38763999999"
                )

                identities = customer_repo.list_identities(
                    tenant_a.id,
                    customer_a.id
                )

                self.assertEqual(len(identities), 2)

                self.assertEqual(
                    {
                        identity.identifier_type
                        for identity in identities
                    },
                    {"phone", "lid"}
                )

                # Podrska za BSUID
                bsuid_customer = customer_repo.create(
                    tenant_id=tenant_a.id
                )

                customer_repo.link_identity(
                    tenant_id=tenant_a.id,
                    customer_id=bsuid_customer.id,
                    channel_id=channel.id,
                    identifier_type="bsuid",
                    identifier_value="test-bsuid-123"
                )

                result = customer_repo.get_by_identity(
                    tenant_id=tenant_a.id,
                    channel_id=channel.id,
                    identifier_type="bsuid",
                    identifier_value="test-bsuid-123"
                )

                self.assertEqual(
                    result.id,
                    bsuid_customer.id
                )

                # Izmjena imena
                customer_repo.update_name(
                    tenant_a.id,
                    customer_a.id,
                    "Ivan Marko Maric"
                )

                self.assertEqual(
                    customer_a.full_name,
                    "Ivan Marko Maric"
                )

                # Izolacija tenanata
                self.assertIsNone(
                    customer_repo.get_by_id(
                        tenant_b.id,
                        customer_a.id
                    )
                )

                self.assertIsNone(
                    customer_repo.update_name(
                        tenant_b.id,
                        customer_a.id,
                        "Invalid Name"
                    )
                )

                self.assertEqual(
                    customer_repo.list_identities(
                        tenant_b.id,
                        customer_a.id
                    ),
                    []
                )

                # Validacija imena
                with self.assertRaises(ValueError):
                    customer_repo.update_name(
                        tenant_a.id,
                        customer_a.id,
                        "   "
                    )

                # Validacija telefonskog broja
                with self.assertRaises(ValueError):
                    customer_repo.create(
                        tenant_id=tenant_a.id,
                        phone_number="invalid"
                    )

                # Deaktiviranje kanala
                channel_repo.set_status(
                    channel.id,
                    "inactive"
                )

                self.assertIsNone(
                    customer_repo.get_by_identity(
                        tenant_id=tenant_a.id,
                        channel_id=channel.id,
                        identifier_type="lid",
                        identifier_value="123456789@lid"
                    )
                )

                # Povijesni identiteti ostaju spremljeni
                self.assertEqual(
                    len(
                        customer_repo.list_identities(
                            tenant_a.id,
                            customer_a.id
                        )
                    ),
                    2
                )

                tenant_id = tenant_a.id
                customer_id = customer_a.id

            finally:
                session.rollback()

        # Repository nije samostalno izvrsio commit
        with SessionLocal() as session:

            customer_repo = CustomerRepository(session)

            self.assertIsNone(
                customer_repo.get_by_id(
                    tenant_id,
                    customer_id
                )
            )


if __name__ == "__main__":
    unittest.main()