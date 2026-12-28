import os
import unittest


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestUserRepository(unittest.TestCase):

    def test_user_repository(self):

        from sqlalchemy import text
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            EmployeeRepository,
            UserRepository,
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
                user_repo = UserRepository(session)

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
                    tenant_a.id,
                    "Salon B"
                )

                salon_c = create_salon(
                    tenant_b.id,
                    "Salon C"
                )

                employee = employee_repo.create(
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    name="Marko"
                )

                other_employee = employee_repo.create(
                    tenant_id=tenant_a.id,
                    salon_id=salon_b.id,
                    name="Ivan"
                )

                staff_employee = employee_repo.create(
                    tenant_id=tenant_a.id, salon_id=salon_a.id, name="Staff colleague"
                )

                # Kreiranje korisnickih racuna
                owner = user_repo.create(
                    email="owner@example.com",
                    full_name="Petar Maric"
                )

                admin = user_repo.create(
                    email="admin@example.com",
                    full_name="Ivana Maric"
                )

                worker = user_repo.create(
                    email="worker@example.com",
                    full_name="Marko Maric"
                )

                owner_id = owner.id

                self.assertTrue(owner.is_active)
                self.assertFalse(owner.is_super_admin)

                # Dohvacanje prema emailu
                result = user_repo.get_by_email(
                    "OWNER@example.com"
                )

                self.assertEqual(
                    result.id,
                    owner_id
                )

                self.assertIsNone(
                    user_repo.get_by_email(
                        "unknown@example.com"
                    )
                )

                # Duplicirani email
                with self.assertRaises(IntegrityError):

                    with session.begin_nested():

                        user_repo.create(
                            email="owner@example.com"
                        )

                # Owner clanstvo
                owner_membership = (
                    user_repo.assign_membership(
                        user_id=owner.id,
                        tenant_id=tenant_a.id,
                        role="owner"
                    )
                )

                self.assertIsNone(
                    owner_membership.salon_id
                )

                # Employee memberships for two salons
                admin_membership_a = (
                    user_repo.assign_membership(
                        user_id=admin.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_a.id,
                        employee_id=staff_employee.id,
                        role="employee"
                    )
                )

                admin_membership_b = (
                    user_repo.assign_membership(
                        user_id=admin.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_b.id,
                        employee_id=other_employee.id,
                        role="employee"
                    )
                )

                # Employee clanstvo
                employee_membership = (
                    user_repo.assign_membership(
                        user_id=worker.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_a.id,
                        employee_id=employee.id,
                        role="employee"
                    )
                )

                self.assertEqual(
                    employee_membership.employee_id,
                    employee.id
                )

                # Ponovljena dodjela iste uloge
                existing = user_repo.assign_membership(
                    user_id=admin.id,
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    employee_id=staff_employee.id,
                    role="employee"
                )

                self.assertEqual(
                    existing.id,
                    admin_membership_a.id
                )

                # Employee has two memberships
                memberships = user_repo.list_memberships(
                    admin.id,
                    tenant_a.id
                )

                self.assertEqual(
                    {m.id for m in memberships},
                    {
                        admin_membership_a.id,
                        admin_membership_b.id
                    }
                )

                # Dohvacanje pojedinacnog clanstva
                result = user_repo.get_membership(
                    worker.id,
                    tenant_a.id,
                    salon_a.id
                )

                self.assertEqual(
                    result.id,
                    employee_membership.id
                )

                # Izolacija poslovnih subjekata
                self.assertEqual(
                    user_repo.list_memberships(
                        admin.id,
                        tenant_b.id
                    ),
                    []
                )

                # Dodjela salona drugog tenanta
                with self.assertRaises(ValueError):

                    user_repo.assign_membership(
                        user_id=admin.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_c.id,
                        employee_id=staff_employee.id,
                        role="employee"
                    )

                # Djelatnik iz drugog salona
                with self.assertRaises(ValueError):

                    user_repo.assign_membership(
                        user_id=worker.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_a.id,
                        employee_id=other_employee.id,
                        role="employee"
                    )

                # Legacy admin role is not supported
                with self.assertRaises(ValueError):

                    user_repo.assign_membership(
                        user_id=admin.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_a.id,
                        role="admin"
                    )

                # Employee bez employee ID-a
                with self.assertRaises(ValueError):

                    user_repo.assign_membership(
                        user_id=worker.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_a.id,
                        role="employee"
                    )

                # Super Admin nije membership uloga
                with self.assertRaises(ValueError):

                    user_repo.assign_membership(
                        user_id=admin.id,
                        tenant_id=tenant_a.id,
                        role="super_admin"
                    )

                # Sprjecavanje implicitne promjene uloge
                with self.assertRaises(ValueError):

                    user_repo.assign_membership(
                        user_id=worker.id,
                        tenant_id=tenant_a.id,
                        salon_id=salon_a.id,
                        employee_id=staff_employee.id,
                        role="employee"
                    )

                # Deaktiviranje jednog clanstva
                result = user_repo.set_membership_active(
                    admin.id,
                    tenant_a.id,
                    salon_a.id,
                    is_active=False
                )

                self.assertFalse(result.is_active)

                memberships = (
                    user_repo.list_effective_memberships(
                        admin.id
                    )
                )

                self.assertEqual(
                    [m.id for m in memberships],
                    [admin_membership_b.id]
                )

                # Povijesna clanstva ostaju spremljena
                memberships = user_repo.list_memberships(
                    admin.id,
                    active_only=False
                )

                self.assertEqual(
                    len(memberships),
                    2
                )

                # Ponovno aktiviranje clanstva
                user_repo.set_membership_active(
                    admin.id,
                    tenant_a.id,
                    salon_a.id,
                    is_active=True
                )

                self.assertEqual(
                    len(
                        user_repo.list_effective_memberships(
                            admin.id
                        )
                    ),
                    2
                )

                # Deaktiviranje djelatnika
                employee_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    employee.id,
                    False
                )

                self.assertEqual(
                    user_repo.list_effective_memberships(
                        worker.id
                    ),
                    []
                )

                # Ponovno aktiviranje djelatnika
                employee_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    employee.id,
                    True
                )

                self.assertEqual(
                    len(
                        user_repo.list_effective_memberships(
                            worker.id
                        )
                    ),
                    1
                )

                # Deaktiviranje salona
                salon_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    False
                )

                memberships = (
                    user_repo.list_effective_memberships(
                        admin.id
                    )
                )

                self.assertEqual(
                    [m.id for m in memberships],
                    [admin_membership_b.id]
                )

                self.assertEqual(
                    user_repo.list_effective_memberships(
                        worker.id
                    ),
                    []
                )

                # Owner i dalje ima tenant clanstvo
                self.assertEqual(
                    len(
                        user_repo.list_effective_memberships(
                            owner.id
                        )
                    ),
                    1
                )

                # Ponovno aktiviranje salona
                salon_repo.set_active(
                    tenant_a.id,
                    salon_a.id,
                    True
                )

                # Suspendiranje poslovnog subjekta
                tenant_repo.update_status(
                    tenant_a.id,
                    "suspended"
                )

                for user in [owner, admin, worker]:

                    self.assertEqual(
                        user_repo.list_effective_memberships(
                            user.id
                        ),
                        []
                    )

                # Ponovno aktiviranje tenanta
                tenant_repo.update_status(
                    tenant_a.id,
                    "active"
                )

                self.assertEqual(
                    len(
                        user_repo.list_effective_memberships(
                            admin.id
                        )
                    ),
                    2
                )

                # Deaktiviranje korisnickog racuna
                user_repo.set_active(
                    admin.id,
                    False
                )

                self.assertEqual(
                    user_repo.list_effective_memberships(
                        admin.id
                    ),
                    []
                )

                # Clanstva nisu izbrisana
                self.assertEqual(
                    len(
                        user_repo.list_memberships(
                            admin.id
                        )
                    ),
                    2
                )

                # Ponovno aktiviranje korisnika
                user_repo.set_active(
                    admin.id,
                    True
                )

                self.assertEqual(
                    len(
                        user_repo.list_effective_memberships(
                            admin.id
                        )
                    ),
                    2
                )

            finally:
                session.rollback()

        # Repository nije samostalno izvrsio commit
        with SessionLocal() as session:

            user_repo = UserRepository(session)

            self.assertIsNone(
                user_repo.get_by_id(owner_id)
            )


if __name__ == "__main__":
    unittest.main()