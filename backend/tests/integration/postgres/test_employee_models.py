import os
import unittest

from decimal import Decimal


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestEmployeeModels(unittest.TestCase):

    def test_employee_service_constraints(self):
        from sqlalchemy.exc import IntegrityError
        from core.database import SessionLocal
        from models import (
            Tenant,
            Salon,
            Employee,
            Service,
            EmployeeService,
        )

        with SessionLocal() as session:
            try:
                tenant = Tenant(name="Test Business")

                salon_a = Salon(
                    tenant=tenant,
                    name="Salon A",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                salon_b = Salon(
                    tenant=tenant,
                    name="Salon B",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                session.add_all([tenant, salon_a, salon_b])
                session.flush()

                employee = Employee(
                    salon_id=salon_a.id,
                    name="Ivan"
                )

                service_a = Service(
                    salon_id=salon_a.id,
                    name="Sisanje",
                    duration_minutes=30,
                    price=Decimal("20.00")
                )

                service_b = Service(
                    salon_id=salon_b.id,
                    name="Pedikura",
                    duration_minutes=45,
                    price=Decimal("30.00")
                )

                session.add_all([
                    employee,
                    service_a,
                    service_b
                ])

                session.flush()

                # Ispravno povezivanje
                assignment = EmployeeService(
                    salon_id=salon_a.id,
                    employee_id=employee.id,
                    service_id=service_a.id,
                    custom_duration_minutes=45
                )

                session.add(assignment)
                session.flush()

                self.assertEqual(
                    assignment.custom_duration_minutes,
                    45
                )

                # Povezivanje s uslugom drugog salona
                with self.assertRaises(IntegrityError):
                    with session.begin_nested():
                        invalid_assignment = EmployeeService(
                            salon_id=salon_a.id,
                            employee_id=employee.id,
                            service_id=service_b.id
                        )

                        session.add(invalid_assignment)
                        session.flush()

                # Neispravno trajanje usluge
                with self.assertRaises(IntegrityError):
                    with session.begin_nested():
                        invalid_service = Service(
                            salon_id=salon_a.id,
                            name="Invalid service",
                            duration_minutes=0
                        )

                        session.add(invalid_service)
                        session.flush()

            finally:
                session.rollback()


if __name__ == "__main__":
    unittest.main()