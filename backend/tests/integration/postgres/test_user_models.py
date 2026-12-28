import os
import unittest


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestUserModels(unittest.TestCase):

    def test_user_membership_constraints(self):
        from sqlalchemy import text
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from models import (
            Tenant,
            Salon,
            Employee,
            User,
            Membership,
        )

        with SessionLocal() as session:
            try:
                # Zastita od testiranja produkcijske baze
                database_name = session.execute(
                    text("SELECT current_database()")
                ).scalar_one()

                self.assertEqual(
                    database_name,
                    "reservix_dev"
                )

                tenant_a = Tenant(name="Business A")
                tenant_b = Tenant(name="Business B")

                session.add_all([tenant_a, tenant_b])
                session.flush()

                def make_salon(tenant, name):
                    return Salon(
                        tenant_id=tenant.id,
                        name=name,
                        city="Mostar",
                        country="BA",
                        currency="BAM",
                        timezone="Europe/Sarajevo"
                    )

                salon_a = make_salon(
                    tenant_a,
                    "Salon A"
                )

                salon_b = make_salon(
                    tenant_a,
                    "Salon B"
                )

                salon_c = make_salon(
                    tenant_b,
                    "Salon C"
                )

                user = User(
                    email="test@example.com",
                    full_name="Test User"
                )

                session.add_all([
                    salon_a,
                    salon_b,
                    salon_c,
                    user
                ])

                session.flush()

                self.assertTrue(user.is_active)
                self.assertFalse(user.is_super_admin)

                employee_a = Employee(
                    salon_id=salon_a.id,
                    name="Marko"
                )

                employee_b = Employee(
                    salon_id=salon_b.id,
                    name="Ivan"
                )

                employee_c = Employee(salon_id=salon_c.id, name="Cross-tenant worker")
                session.add_all([
                    employee_a,
                    employee_b,
                    employee_c
                ])

                session.flush()

                # Owner na razini poslovnog subjekta
                owner = Membership(
                    user_id=user.id,
                    tenant_id=tenant_a.id,
                    role="owner"
                )

                # Employee membership in the first salon
                admin = Membership(
                    user_id=user.id,
                    tenant_id=tenant_a.id,
                    salon_id=salon_a.id,
                    employee_id=employee_a.id,
                    role="employee"
                )

                # Employee s vlastitim rasporedom
                employee_membership = Membership(
                    user_id=user.id,
                    tenant_id=tenant_a.id,
                    salon_id=salon_b.id,
                    employee_id=employee_b.id,
                    role="employee"
                )

                session.add_all([
                    owner,
                    admin,
                    employee_membership
                ])

                session.flush()

                self.assertIsNotNone(owner.id)
                self.assertIsNotNone(admin.id)
                self.assertIsNotNone(
                    employee_membership.id
                )

                self.assertIsNone(owner.salon_id)

                self.assertEqual(
                    employee_membership.employee_id,
                    employee_b.id
                )

                invalid_records = [
                    (
                        "Duplicate account email",
                        User(
                            email="test@example.com"
                        )
                    ),
                    (
                        "Duplicate owner membership",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_a.id,
                            role="owner"
                        )
                    ),
                    (
                        "Duplicate salon membership",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_a.id,
                            salon_id=salon_a.id,
                            employee_id=employee_a.id,
                            role="employee"
                        )
                    ),
                    (
                        "Legacy admin role",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_b.id,
                            salon_id=salon_c.id,
                            role="admin"
                        )
                    ),
                    (
                        "Cross-tenant salon",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_a.id,
                            salon_id=salon_c.id,
                            employee_id=employee_c.id,
                            role="employee"
                        )
                    ),
                    (
                        "Employee from another salon",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_a.id,
                            salon_id=salon_b.id,
                            employee_id=employee_a.id,
                            role="employee"
                        )
                    ),
                    (
                        "Employee without employee ID",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_b.id,
                            salon_id=salon_c.id,
                            role="employee"
                        )
                    ),
                    (
                        "Owner with salon scope",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_b.id,
                            salon_id=salon_c.id,
                            role="owner"
                        )
                    ),
                    (
                        "Invalid role",
                        Membership(
                            user_id=user.id,
                            tenant_id=tenant_b.id,
                            role="invalid"
                        )
                    ),
                ]

                for label, record in invalid_records:
                    with self.subTest(label=label):
                        with self.assertRaises(IntegrityError):
                            with session.begin_nested():
                                session.add(record)
                                session.flush()

                # Deaktiviranje korisnickog clanstva
                admin.is_active = False

                session.flush()

                self.assertFalse(admin.is_active)

            finally:
                session.rollback()


if __name__ == "__main__":
    unittest.main()