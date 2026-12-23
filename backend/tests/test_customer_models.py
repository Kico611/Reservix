import os
import unittest


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestCustomerModels(unittest.TestCase):

    def test_customer_identity_constraints(self):
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from models import (
            Tenant,
            Salon,
            Customer,
            CustomerIdentity,
            WhatsAppChannel,
            SalonChannel,
        )

        with SessionLocal() as session:
            try:
                tenant_a = Tenant(name="Business A")
                tenant_b = Tenant(name="Business B")

                session.add_all([tenant_a, tenant_b])
                session.flush()

                salon_a = Salon(
                    tenant_id=tenant_a.id,
                    name="Salon A",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                salon_b = Salon(
                    tenant_id=tenant_b.id,
                    name="Salon B",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                channel = WhatsAppChannel(
                    name="Shared test channel",
                    provider="whapi",
                    provider_channel_id="customer-test-channel",
                    phone_number="+38763000001",
                    credential_ref="test-secret-ref",
                    channel_type="shared",
                    status="active"
                )

                customer_a = Customer(
                    tenant_id=tenant_a.id,
                    full_name="Ivan Maric",
                    phone_number=None
                )

                customer_b = Customer(
                    tenant_id=tenant_b.id,
                    full_name="Ivan Maric",
                    phone_number=None
                )

                session.add_all([
                    salon_a,
                    salon_b,
                    channel,
                    customer_a,
                    customer_b
                ])

                session.flush()

                session.add_all([
                    SalonChannel(
                        channel_id=channel.id,
                        salon_id=salon_a.id,
                        channel_type="shared"
                    ),
                    SalonChannel(
                        channel_id=channel.id,
                        salon_id=salon_b.id,
                        channel_type="shared"
                    )
                ])

                session.flush()

                # Klijent bez telefonskog broja
                self.assertIsNotNone(customer_a.id)
                self.assertIsNone(customer_a.phone_number)

                identity_a = CustomerIdentity(
                    tenant_id=tenant_a.id,
                    customer_id=customer_a.id,
                    channel_id=channel.id,
                    identifier_type="lid",
                    identifier_value="123456789@lid",
                    username="ivan.maric"
                )

                # Isti WhatsApp korisnik kod drugog
                # poslovnog subjekta
                identity_b = CustomerIdentity(
                    tenant_id=tenant_b.id,
                    customer_id=customer_b.id,
                    channel_id=channel.id,
                    identifier_type="lid",
                    identifier_value="123456789@lid"
                )

                session.add_all([
                    identity_a,
                    identity_b
                ])

                session.flush()

                self.assertNotEqual(
                    customer_a.id,
                    customer_b.id
                )

                # Dodatni identifikator istog klijenta
                customer_a.phone_number = "+38763000002"

                phone_identity = CustomerIdentity(
                    tenant_id=tenant_a.id,
                    customer_id=customer_a.id,
                    channel_id=channel.id,
                    identifier_type="phone",
                    identifier_value="+38763000002"
                )

                session.add(phone_identity)
                session.flush()

                # Promjena usernamea ne mijenja identitet
                original_id = identity_a.id
                identity_a.username = "ivan.new"

                session.flush()

                self.assertEqual(
                    identity_a.id,
                    original_id
                )

                invalid_records = [
                    (
                        "Duplicate identity",
                        CustomerIdentity(
                            tenant_id=tenant_a.id,
                            customer_id=customer_a.id,
                            channel_id=channel.id,
                            identifier_type="lid",
                            identifier_value="123456789@lid"
                        )
                    ),
                    (
                        "Cross-tenant identity",
                        CustomerIdentity(
                            tenant_id=tenant_b.id,
                            customer_id=customer_a.id,
                            channel_id=channel.id,
                            identifier_type="lid",
                            identifier_value="987654321@lid"
                        )
                    ),
                    (
                        "Duplicate phone number",
                        Customer(
                            tenant_id=tenant_a.id,
                            full_name="Another customer",
                            phone_number="+38763000002"
                        )
                    ),
                    (
                        "Invalid identifier type",
                        CustomerIdentity(
                            tenant_id=tenant_a.id,
                            customer_id=customer_a.id,
                            channel_id=channel.id,
                            identifier_type="invalid",
                            identifier_value="test"
                        )
                    ),
                    (
                        "Invalid phone number",
                        Customer(
                            tenant_id=tenant_a.id,
                            full_name="Test customer",
                            phone_number="invalid"
                        )
                    ),
                    (
                        "Empty customer name",
                        Customer(
                            tenant_id=tenant_a.id,
                            full_name="   "
                        )
                    ),
                ]

                for label, record in invalid_records:
                    with self.subTest(label=label):
                        with self.assertRaises(IntegrityError):
                            with session.begin_nested():
                                session.add(record)
                                session.flush()

            finally:
                session.rollback()


if __name__ == "__main__":
    unittest.main()