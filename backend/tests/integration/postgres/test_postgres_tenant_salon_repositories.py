import os
import unittest


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestTenantSalonRepositories(unittest.TestCase):

    def test_tenant_and_salon_repositories(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
        )

        with SessionLocal() as session:
            try:
                database_name = session.execute(
                    text("SELECT current_database()")
                ).scalar_one()

                self.assertEqual(
                    database_name,
                    "reservix_dev"
                )

                tenant_repo = TenantRepository(session)
                salon_repo = SalonRepository(session)

                # Kreiranje dva poslovna subjekta
                tenant_a = tenant_repo.create(
                    name="Repository Business A"
                )

                tenant_b = tenant_repo.create(
                    name="Repository Business B"
                )

                tenant_a_id = tenant_a.id
                tenant_b_id = tenant_b.id

                self.assertIsNotNone(tenant_a_id)
                self.assertEqual(
                    tenant_a.status,
                    "active"
                )

                # Kreiranje salona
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
                    tenant_a_id,
                    "Salon A"
                )

                salon_b = create_salon(
                    tenant_a_id,
                    "Salon B"
                )

                salon_c = create_salon(
                    tenant_b_id,
                    "Salon C"
                )

                salon_a_id = salon_a.id
                salon_b_id = salon_b.id
                salon_c_id = salon_c.id

                # Dohvacanje poslovnog subjekta
                result = tenant_repo.get_by_id(
                    tenant_a_id
                )

                self.assertEqual(
                    result.id,
                    tenant_a_id
                )

                # Dohvacanje ispravnog salona
                result = salon_repo.get_by_id(
                    tenant_a_id,
                    salon_a_id
                )

                self.assertEqual(
                    result.id,
                    salon_a_id
                )

                # Pristup salonu drugog tenanta
                result = salon_repo.get_by_id(
                    tenant_a_id,
                    salon_c_id
                )

                self.assertIsNone(result)

                # Dohvacanje svih salona tenanta
                salons = salon_repo.list_by_tenant(
                    tenant_a_id
                )

                self.assertEqual(
                    {salon.id for salon in salons},
                    {salon_a_id, salon_b_id}
                )

                # Deaktiviranje salona
                salon_repo.set_active(
                    tenant_a_id,
                    salon_b_id,
                    False
                )

                salons = salon_repo.list_by_tenant(
                    tenant_a_id
                )

                self.assertEqual(
                    {salon.id for salon in salons},
                    {salon_a_id}
                )

                # Ukljucivanje neaktivnih salona
                salons = salon_repo.list_by_tenant(
                    tenant_a_id,
                    active_only=False
                )

                self.assertEqual(len(salons), 2)

                # Pokusaj izmjene tudjeg salona
                result = salon_repo.set_active(
                    tenant_a_id,
                    salon_c_id,
                    False
                )

                self.assertIsNone(result)
                self.assertTrue(salon_c.is_active)

                # Suspendiranje poslovnog subjekta
                tenant_repo.update_status(
                    tenant_a_id,
                    "suspended"
                )

                self.assertEqual(
                    tenant_a.status,
                    "suspended"
                )

                self.assertEqual(
                    salon_repo.list_by_tenant(
                        tenant_a_id
                    ),
                    []
                )

                # Aktivni poslovni subjekti
                active_ids = {
                    tenant.id
                    for tenant in tenant_repo.list_all()
                }

                self.assertNotIn(
                    tenant_a_id,
                    active_ids
                )

                self.assertIn(
                    tenant_b_id,
                    active_ids
                )

                # Neispravan status
                with self.assertRaises(ValueError):
                    tenant_repo.update_status(
                        tenant_a_id,
                        "invalid"
                    )

            finally:
                session.rollback()

        # Provjera da repository nije sam napravio commit
        with SessionLocal() as session:

            tenant_repo = TenantRepository(session)
            salon_repo = SalonRepository(session)

            self.assertIsNone(
                tenant_repo.get_by_id(tenant_a_id)
            )

            self.assertIsNone(
                salon_repo.get_by_id(
                    tenant_a_id,
                    salon_a_id
                )
            )


if __name__ == "__main__":
    unittest.main()