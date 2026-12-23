import os
import unittest

from datetime import datetime, timezone
from decimal import Decimal


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestAppointmentRepository(unittest.TestCase):

    def test_appointment_repository(self):

        from sqlalchemy import text
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            EmployeeRepository,
            ServiceRepository,
            ChannelRepository,
            CustomerRepository,
            AppointmentRepository,
        )

        def at(hour, minute=0):
            return datetime(
                2027, 1, 18, hour, minute,
                tzinfo=timezone.utc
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
                employee_repo = EmployeeRepository(session)
                service_repo = ServiceRepository(session)
                channel_repo = ChannelRepository(session)
                customer_repo = CustomerRepository(session)
                appointment_repo = AppointmentRepository(
                    session
                )

                tenant = tenant_repo.create(
                    name="Appointment Business"
                )

                other_tenant = tenant_repo.create(
                    name="Other Business"
                )

                salon = salon_repo.create(
                    tenant_id=tenant.id,
                    name="Test Salon",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                employee_a = employee_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    name="Marko"
                )

                employee_b = employee_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    name="Ivan"
                )

                service = service_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    name="Sisanje",
                    duration_minutes=30,
                    price=Decimal("20.00")
                )

                for employee in [employee_a, employee_b]:

                    service_repo.assign_to_employee(
                        tenant_id=tenant.id,
                        salon_id=salon.id,
                        employee_id=employee.id,
                        service_id=service.id
                    )

                customer = customer_repo.create(
                    tenant_id=tenant.id,
                    full_name="Petar Maric"
                )

                another_customer = customer_repo.create(
                    tenant_id=tenant.id,
                    full_name="Luka Juric"
                )

                other_customer = customer_repo.create(
                    tenant_id=other_tenant.id,
                    full_name="Other Customer"
                )

                channel = channel_repo.create(
                    name="Test Channel",
                    provider="whapi",
                    provider_channel_id="appointment-repo-test",
                    phone_number="+38763000001",
                    credential_ref="test-secret",
                    channel_type="shared",
                    status="active"
                )

                channel_repo.link_salon(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    channel_id=channel.id
                )

                tenant_id = tenant.id
                salon_id = salon.id

                def create_appointment(
                    employee_id,
                    starts_at,
                    ends_at,
                    **overrides
                ):
                    values = {
                        "tenant_id": tenant_id,
                        "salon_id": salon_id,
                        "employee_id": employee_id,
                        "service_id": service.id,
                        "customer_id": customer.id,
                        "channel_id": channel.id,
                        "starts_at": starts_at,
                        "ends_at": ends_at,
                        "price": Decimal("20.00"),
                        "currency": "BAM",
                        "source": "whatsapp"
                    }

                    values.update(overrides)

                    return appointment_repo.create(
                        **values
                    )

                # Kreiranje prve rezervacije
                first = create_appointment(
                    employee_a.id,
                    at(9),
                    at(9, 30)
                )

                first_id = first.id

                self.assertEqual(
                    first.status,
                    "confirmed"
                )

                # Dohvacanje rezervacije
                result = appointment_repo.get_by_id(
                    tenant_id,
                    salon_id,
                    first_id
                )

                self.assertEqual(
                    result.id,
                    first_id
                )

                # Preklapanje rezervacija
                with self.assertRaises(
                    IntegrityError
                ) as error:

                    with session.begin_nested():

                        create_appointment(
                            employee_a.id,
                            at(9, 15),
                            at(9, 45)
                        )

                self.assertEqual(
                    error.exception.orig.sqlstate,
                    "23P01"
                )

                # Isti termin kod drugog djelatnika
                second = create_appointment(
                    employee_b.id,
                    at(9),
                    at(9, 30),
                    customer_id=another_customer.id
                )

                # Sljedeci termin kod prvog djelatnika
                third = create_appointment(
                    employee_a.id,
                    at(9, 30),
                    at(10)
                )

                # Rezervacije cijelog salona
                appointments = (
                    appointment_repo.list_by_salon(
                        tenant_id,
                        salon_id,
                        at(8),
                        at(16),
                        status="confirmed"
                    )
                )

                self.assertEqual(
                    {a.id for a in appointments},
                    {first.id, second.id, third.id}
                )

                # Rezervacije jednog djelatnika
                appointments = (
                    appointment_repo.list_by_employee(
                        tenant_id,
                        salon_id,
                        employee_a.id,
                        at(8),
                        at(16)
                    )
                )

                self.assertEqual(
                    [a.id for a in appointments],
                    [first.id, third.id]
                )

                # Zauzeti vremenski intervali
                busy = appointment_repo.list_busy_intervals(
                    tenant_id,
                    salon_id,
                    employee_a.id,
                    at(8),
                    at(16)
                )

                self.assertEqual(
                    busy,
                    [
                        (at(9), at(9, 30)),
                        (at(9, 30), at(10))
                    ]
                )

                # Buduce rezervacije klijenta
                appointments = (
                    appointment_repo.list_by_customer(
                        tenant_id,
                        customer.id,
                        from_at=at(8),
                        status="confirmed"
                    )
                )

                self.assertEqual(
                    [a.id for a in appointments],
                    [first.id, third.id]
                )

                # Pristup rezervaciji drugog tenanta
                self.assertIsNone(
                    appointment_repo.get_by_id(
                        other_tenant.id,
                        salon_id,
                        first_id
                    )
                )

                self.assertEqual(
                    appointment_repo.list_by_salon(
                        other_tenant.id,
                        salon_id,
                        at(8),
                        at(16)
                    ),
                    []
                )

                # Klijent drugog poslovnog subjekta
                with self.assertRaises(ValueError):
                    create_appointment(
                        employee_a.id,
                        at(11),
                        at(11, 30),
                        customer_id=other_customer.id
                    )

                # Neispravan vremenski interval
                with self.assertRaises(ValueError):
                    create_appointment(
                        employee_a.id,
                        at(12),
                        at(11)
                    )

                # WhatsApp rezervacija bez kanala
                with self.assertRaises(ValueError):
                    create_appointment(
                        employee_a.id,
                        at(13),
                        at(13, 30),
                        channel_id=None
                    )

                # Drugi klijent ne moze otkazati termin
                self.assertIsNone(
                    appointment_repo.cancel(
                        tenant_id,
                        salon_id,
                        first_id,
                        customer_id=another_customer.id
                    )
                )

                # Drugi tenant ne moze otkazati termin
                self.assertIsNone(
                    appointment_repo.cancel(
                        other_tenant.id,
                        salon_id,
                        first_id
                    )
                )

                # Otkazivanje rezervacije
                cancelled = appointment_repo.cancel(
                    tenant_id,
                    salon_id,
                    first_id,
                    customer_id=customer.id
                )

                self.assertEqual(
                    cancelled.status,
                    "cancelled"
                )

                self.assertIsNotNone(
                    cancelled.cancelled_at
                )

                # Ponovljeno otkazivanje
                self.assertIsNone(
                    appointment_repo.cancel(
                        tenant_id,
                        salon_id,
                        first_id
                    )
                )

                # Otkazani termin vise nije zauzet
                busy = appointment_repo.list_busy_intervals(
                    tenant_id,
                    salon_id,
                    employee_a.id,
                    at(8),
                    at(16)
                )

                self.assertEqual(
                    busy,
                    [(at(9, 30), at(10))]
                )

                # Ponovna rezervacija otkazanog termina
                replacement = create_appointment(
                    employee_a.id,
                    at(9),
                    at(9, 30),
                    customer_id=another_customer.id
                )

                self.assertIsNotNone(
                    replacement.id
                )

                # Povijest otkazane rezervacije
                history = (
                    appointment_repo.list_by_customer(
                        tenant_id,
                        customer.id,
                        status="cancelled"
                    )
                )

                self.assertEqual(
                    [a.id for a in history],
                    [first_id]
                )

                # Rucna rezervacija bez WhatsApp kanala
                manual = create_appointment(
                    employee_a.id,
                    at(11),
                    at(11, 30),
                    source="admin",
                    channel_id=None
                )

                self.assertEqual(
                    manual.source,
                    "admin"
                )

                self.assertIsNone(
                    manual.channel_id
                )

                # Deaktiviran WhatsApp kanal
                channel_repo.set_status(
                    channel.id,
                    "inactive"
                )

                with self.assertRaises(ValueError):
                    create_appointment(
                        employee_a.id,
                        at(14),
                        at(14, 30)
                    )

                # Deaktivirani djelatnik
                employee_repo.set_active(
                    tenant_id,
                    salon_id,
                    employee_a.id,
                    False
                )

                with self.assertRaises(ValueError):
                    create_appointment(
                        employee_a.id,
                        at(15),
                        at(15, 30),
                        source="admin",
                        channel_id=None
                    )

            finally:
                session.rollback()

        # Repository nije samostalno izvrsio commit
        with SessionLocal() as session:

            appointment_repo = AppointmentRepository(
                session
            )

            self.assertIsNone(
                appointment_repo.get_by_id(
                    tenant_id,
                    salon_id,
                    first_id
                )
            )


if __name__ == "__main__":
    unittest.main()