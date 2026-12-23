import os
import unittest

from decimal import Decimal


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestEmployeeServiceRepositories(unittest.TestCase):

    def test_employee_service_repositories(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            EmployeeRepository,
            ServiceRepository,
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

                ivan = employee_repo.create(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    name="Ivan"
                )

                marko = employee_repo.create(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    name="Marko"
                )

                ana = employee_repo.create(
                    tenant_id=tenant_b.id,
                    salon_id=salon_b.id,
                    name="Ana"
                )

                haircut = service_repo.create(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    name="Sisanje",
                    duration_minutes=30,
                    price=Decimal("15.00")
                )

                pedicure = service_repo.create(
                    tenant_id=tenant_b.id,
                    salon_id=salon_b.id,
                    name="Pedikura",
                    duration_minutes=45,
                    price=Decimal("30.00")
                )

                # Dohvacanje djelatnika salona
                employees = employee_repo.list_by_salon(
                    tenant_a.id,
                    salon_a.id
                )

                self.assertEqual(
                    {employee.id for employee in employees},
                    {ivan.id, marko.id}
                )

                # Dohvacanje usluga salona
                services = service_repo.list_by_salon(
                    tenant_a.id,
                    salon_a.id
                )

                self.assertEqual(
                    [service.id for service in services],
                    [haircut.id]
                )

                # Izolacija poslovnih subjekata
                self.assertIsNone(
                    employee_repo.get_by_id(
                        tenant_a.id,
                        salon_b.id,
                        ana.id
                    )
                )

                self.assertIsNone(
                    service_repo.get_by_id(
                        tenant_a.id,
                        salon_b.id,
                        pedicure.id
                    )
                )

                with self.assertRaises(ValueError):
                    employee_repo.create(
                        tenant_id=tenant_a.id,
                        salon_id=salon_b.id,
                        name="Invalid employee"
                    )

                # Standardna konfiguracija
                service_repo.assign_to_employee(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    employee_id=ivan.id,
                    service_id=haircut.id
                )

                # Individualna konfiguracija
                service_repo.assign_to_employee(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    employee_id=marko.id,
                    service_id=haircut.id,
                    custom_duration_minutes=45,
                    custom_price=Decimal("20.00")
                )

                options = (
                    service_repo.list_employees_for_service(
                        tenant_a.id,
                        salon_a.id,
                        haircut.id
                    )
                )

                self.assertEqual(len(options), 2)

                by_employee = {
                    option.employee_id: option
                    for option in options
                }

                self.assertEqual(
                    by_employee[ivan.id].duration_minutes,
                    30
                )

                self.assertEqual(
                    by_employee[ivan.id].price,
                    Decimal("15.00")
                )

                self.assertEqual(
                    by_employee[marko.id].duration_minutes,
                    45
                )

                self.assertEqual(
                    by_employee[marko.id].price,
                    Decimal("20.00")
                )

                # Neispravno povezivanje izmedju salona
                with self.assertRaises(ValueError):
                    service_repo.assign_to_employee(
                        tenant_id=tenant_a.id,
                        salon_id=salon_a.id,
                        employee_id=ivan.id,
                        service_id=pedicure.id
                    )

                # Azuriranje postojece konfiguracije
                service_repo.assign_to_employee(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    employee_id=marko.id,
                    service_id=haircut.id,
                    custom_duration_minutes=40,
                    custom_price=Decimal("0.00")
                )

                options = (
                    service_repo.list_employees_for_service(
                        tenant_a.id,
                        salon_a.id,
                        haircut.id
                    )
                )

                self.assertEqual(len(options), 2)

                by_employee = {
                    option.employee_id: option
                    for option in options
                }

                self.assertEqual(
                    by_employee[marko.id].duration_minutes,
                    40
                )

                self.assertEqual(
                    by_employee[marko.id].price,
                    Decimal("0.00")
                )

                # Deaktiviranje veze djelatnika i usluge
                assignment = service_repo.set_assignment_active(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    employee_id=marko.id,
                    service_id=haircut.id,
                    is_active=False
                )

                self.assertFalse(assignment.is_active)

                self.assertEqual(
                    assignment.custom_duration_minutes,
                    40
                )

                options = (
                    service_repo.list_employees_for_service(
                        tenant_a.id,
                        salon_a.id,
                        haircut.id
                    )
                )

                self.assertEqual(
                    [option.employee_id for option in options],
                    [ivan.id]
                )

                # Ponovno aktiviranje veze
                service_repo.set_assignment_active(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    employee_id=marko.id,
                    service_id=haircut.id,
                    is_active=True
                )

                # Deaktiviranje djelatnika
                employee_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    marko.id,
                    False
                )

                options = (
                    service_repo.list_employees_for_service(
                        tenant_a.id,
                        salon_a.id,
                        haircut.id
                    )
                )

                self.assertEqual(
                    [option.employee_id for option in options],
                    [ivan.id]
                )

                # Deaktiviranje usluge
                service_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    haircut.id,
                    False
                )

                self.assertEqual(
                    service_repo.list_employees_for_service(
                        tenant_a.id,
                        salon_a.id,
                        haircut.id
                    ),
                    []
                )

                # Ponovno aktiviranje usluge
                service_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    haircut.id,
                    True
                )

                # Suspendiranje poslovnog subjekta
                tenant_repo.update_status(
                    tenant_a.id,
                    "suspended"
                )

                self.assertEqual(
                    employee_repo.list_by_salon(
                        tenant_a.id,
                        salon_a.id
                    ),
                    []
                )

                self.assertEqual(
                    service_repo.list_by_salon(
                        tenant_a.id,
                        salon_a.id
                    ),
                    []
                )

                self.assertEqual(
                    service_repo.list_employees_for_service(
                        tenant_a.id,
                        salon_a.id,
                        haircut.id
                    ),
                    []
                )

                tenant_id = tenant_a.id
                salon_id = salon_a.id
                employee_id = ivan.id
                service_id = haircut.id

            finally:
                session.rollback()

        # Provjera da repositoryji nisu izvrsili commit
        with SessionLocal() as session:

            employee_repo = EmployeeRepository(session)
            service_repo = ServiceRepository(session)

            self.assertIsNone(
                employee_repo.get_by_id(
                    tenant_id,
                    salon_id,
                    employee_id
                )
            )

            self.assertIsNone(
                service_repo.get_by_id(
                    tenant_id,
                    salon_id,
                    service_id
                )
            )


if __name__ == "__main__":
    unittest.main()