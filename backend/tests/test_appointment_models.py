import os
import unittest

from datetime import datetime, timezone
from decimal import Decimal


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestAppointmentModels(unittest.TestCase):

    def test_appointment_constraints(self):
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from models import (
            Tenant,
            Salon,
            Employee,
            Service,
            EmployeeService,
            Customer,
            Appointment,
        )

        def at(hour, minute=0):
            return datetime(
                2027, 1, 18, hour, minute,
                tzinfo=timezone.utc
            )

        with SessionLocal() as session:
            try:
                tenant = Tenant(name="Appointment Test")
                other_tenant = Tenant(name="Other Business")

                session.add_all([tenant, other_tenant])
                session.flush()

                salon = Salon(
                    tenant_id=tenant.id,
                    name="Test Salon",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                customer = Customer(
                    tenant_id=tenant.id,
                    full_name="Ivan Maric"
                )

                other_customer = Customer(
                    tenant_id=other_tenant.id,
                    full_name="Other Customer"
                )

                session.add_all([
                    salon,
                    customer,
                    other_customer
                ])

                session.flush()

                employee_a = Employee(
                    salon_id=salon.id,
                    name="Marko"
                )

                employee_b = Employee(
                    salon_id=salon.id,
                    name="Petar"
                )

                service = Service(
                    salon_id=salon.id,
                    name="Sisanje",
                    duration_minutes=30,
                    price=Decimal("20.00")
                )

                session.add_all([
                    employee_a,
                    employee_b,
                    service
                ])

                session.flush()

                session.add_all([
                    EmployeeService(
                        salon_id=salon.id,
                        employee_id=employee_a.id,
                        service_id=service.id
                    ),
                    EmployeeService(
                        salon_id=salon.id,
                        employee_id=employee_b.id,
                        service_id=service.id
                    )
                ])

                session.flush()

                def make_appointment(
                    employee,
                    start,
                    end,
                    **overrides
                ):
                    values = {
                        "tenant_id": tenant.id,
                        "salon_id": salon.id,
                        "employee_id": employee.id,
                        "service_id": service.id,
                        "customer_id": customer.id,
                        "starts_at": start,
                        "ends_at": end,
                        "price": Decimal("20.00"),
                        "currency": "BAM",
                        "status": "confirmed",
                        "source": "admin",
                    }

                    values.update(overrides)

                    return Appointment(**values)

                # Prva rezervacija: 09:00 - 09:30
                first = make_appointment(
                    employee_a,
                    at(9),
                    at(9, 30)
                )

                session.add(first)
                session.flush()

                self.assertIsNotNone(first.id)

                # Preklapanje termina istog djelatnika
                with self.assertRaises(IntegrityError) as error:
                    with session.begin_nested():
                        session.add(
                            make_appointment(
                                employee_a,
                                at(9, 15),
                                at(9, 45)
                            )
                        )
                        session.flush()

                # PostgreSQL exclusion violation
                self.assertEqual(
                    error.exception.orig.sqlstate,
                    "23P01"
                )

                # Isti termin kod drugog djelatnika
                second = make_appointment(
                    employee_b,
                    at(9),
                    at(9, 30)
                )

                # Uzastopni termin kod prvog djelatnika
                third = make_appointment(
                    employee_a,
                    at(9, 30),
                    at(10)
                )

                session.add_all([second, third])
                session.flush()

                self.assertIsNotNone(second.id)
                self.assertIsNotNone(third.id)

                # Klijent drugog poslovnog subjekta
                with self.assertRaises(IntegrityError):
                    with session.begin_nested():
                        session.add(
                            make_appointment(
                                employee_a,
                                at(11),
                                at(11, 30),
                                customer_id=other_customer.id
                            )
                        )
                        session.flush()

                # Neispravan vremenski interval
                with self.assertRaises(IntegrityError):
                    with session.begin_nested():
                        session.add(
                            make_appointment(
                                employee_a,
                                at(12),
                                at(11)
                            )
                        )
                        session.flush()

                # Otkazivanje prve rezervacije
                first.status = "cancelled"
                first.cancelled_at = datetime.now(
                    timezone.utc
                )

                session.flush()

                # Otkazani termin ponovno je dostupan
                replacement = make_appointment(
                    employee_a,
                    at(9),
                    at(9, 30)
                )

                session.add(replacement)
                session.flush()

                self.assertIsNotNone(replacement.id)
                self.assertEqual(first.status, "cancelled")

                # WhatsApp rezervacija bez kanala
                with self.assertRaises(IntegrityError):
                    with session.begin_nested():
                        session.add(
                            make_appointment(
                                employee_a,
                                at(13),
                                at(13, 30),
                                source="whatsapp"
                            )
                        )
                        session.flush()

            finally:
                session.rollback()


if __name__ == "__main__":
    unittest.main()