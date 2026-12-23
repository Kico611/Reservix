import os
import unittest

from datetime import date, time, datetime, timezone


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestScheduleRepository(unittest.TestCase):

    def test_schedule_repository(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            EmployeeRepository,
            ScheduleRepository,
        )

        def at(hour, minute=0, day=18):
            return datetime(
                2027, 1, day, hour, minute,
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
                schedule_repo = ScheduleRepository(session)

                tenant = tenant_repo.create(
                    name="Schedule Business"
                )

                other_tenant = tenant_repo.create(
                    name="Other Business"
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

                salon = create_salon(
                    tenant.id,
                    "Schedule Salon"
                )

                other_salon = create_salon(
                    tenant.id,
                    "Other Salon"
                )

                employee = employee_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    name="Marko"
                )

                tenant_id = tenant.id
                salon_id = salon.id
                employee_id = employee.id

                scope = {
                    "tenant_id": tenant_id,
                    "salon_id": salon_id,
                    "employee_id": employee_id
                }

                # Dvokratno radno vrijeme
                records = (
                    schedule_repo.replace_working_hours(
                        **scope,
                        day_of_week=0,
                        intervals=[
                            (time(8), time(12)),
                            (time(14), time(18))
                        ]
                    )
                )

                self.assertEqual(len(records), 2)

                # Dohvacanje rasporeda za ponedjeljak
                records = schedule_repo.get_working_hours(
                    **scope,
                    day_of_week=0
                )

                self.assertEqual(
                    [
                        (r.start_time, r.end_time)
                        for r in records
                    ],
                    [
                        (time(8), time(12)),
                        (time(14), time(18))
                    ]
                )

                # Neispravne smjene koje se preklapaju
                with self.assertRaises(ValueError):
                    schedule_repo.replace_working_hours(
                        **scope,
                        day_of_week=0,
                        intervals=[
                            (time(8), time(14)),
                            (time(12), time(18))
                        ]
                    )

                # Prethodni raspored nije uklonjen
                records = schedule_repo.get_working_hours(
                    **scope,
                    day_of_week=0
                )

                self.assertEqual(len(records), 2)

                # Promjena rasporeda
                schedule_repo.replace_working_hours(
                    **scope,
                    day_of_week=0,
                    intervals=[
                        (time(9), time(17))
                    ]
                )

                records = schedule_repo.get_working_hours(
                    **scope,
                    day_of_week=0
                )

                self.assertEqual(len(records), 1)
                self.assertEqual(
                    records[0].start_time,
                    time(9)
                )

                # Uklanjanje radnog vremena za taj dan
                schedule_repo.replace_working_hours(
                    **scope,
                    day_of_week=0,
                    intervals=[]
                )

                self.assertEqual(
                    schedule_repo.get_working_hours(
                        **scope,
                        day_of_week=0
                    ),
                    []
                )

                # Ponovno postavljanje radnog vremena
                schedule_repo.replace_working_hours(
                    **scope,
                    day_of_week=0,
                    intervals=[(time(8), time(16))]
                )

                # Izmjena smjene za odredjeni datum
                target_date = date(2027, 1, 18)

                override = schedule_repo.set_override(
                    **scope,
                    target_date=target_date,
                    start_time=time(12),
                    end_time=time(20)
                )

                override_id = override.id

                self.assertFalse(override.is_day_off)

                result = schedule_repo.get_override(
                    **scope,
                    target_date=target_date
                )

                self.assertEqual(
                    result.start_time,
                    time(12)
                )

                # Azuriranje postojeceg zapisa
                override = schedule_repo.set_override(
                    **scope,
                    target_date=target_date,
                    is_day_off=True
                )

                self.assertEqual(
                    override.id,
                    override_id
                )

                self.assertTrue(override.is_day_off)
                self.assertIsNone(override.start_time)
                self.assertIsNone(override.end_time)

                # Neispravan slobodan dan
                with self.assertRaises(ValueError):
                    schedule_repo.set_override(
                        **scope,
                        target_date=target_date,
                        is_day_off=True,
                        start_time=time(8),
                        end_time=time(16)
                    )

                # Povratak na redovni raspored
                self.assertTrue(
                    schedule_repo.delete_override(
                        **scope,
                        target_date=target_date
                    )
                )

                self.assertIsNone(
                    schedule_repo.get_override(
                        **scope,
                        target_date=target_date
                    )
                )

                # Kreiranje pauze
                pause = schedule_repo.create_time_block(
                    **scope,
                    starts_at=at(12),
                    ends_at=at(12, 30),
                    block_type="break"
                )

                # Vis ednevni godisnji odmor
                vacation = (
                    schedule_repo.create_time_block(
                        **scope,
                        starts_at=at(0, day=17),
                        ends_at=at(0, day=20),
                        block_type="vacation"
                    )
                )

                blocks = schedule_repo.list_time_blocks(
                    **scope,
                    starts_at=at(8),
                    ends_at=at(16)
                )

                self.assertEqual(
                    {block.id for block in blocks},
                    {pause.id, vacation.id}
                )

                # Pauza koja zavrsava tocno na
                # pocetku trazenog intervala
                blocks = schedule_repo.list_time_blocks(
                    **scope,
                    starts_at=at(12, 30),
                    ends_at=at(16)
                )

                self.assertEqual(
                    [block.id for block in blocks],
                    [vacation.id]
                )

                # Neispravni interval blokade
                with self.assertRaises(ValueError):
                    schedule_repo.create_time_block(
                        **scope,
                        starts_at=at(14),
                        ends_at=at(13),
                        block_type="break"
                    )

                # Datetime bez vremenske zone
                with self.assertRaises(ValueError):
                    schedule_repo.create_time_block(
                        **scope,
                        starts_at=datetime(
                            2027, 1, 18, 12
                        ),
                        ends_at=datetime(
                            2027, 1, 18, 13
                        ),
                        block_type="break"
                    )

                # Izolacija tenanata i salona
                wrong_scopes = [
                    {
                        **scope,
                        "tenant_id": other_tenant.id
                    },
                    {
                        **scope,
                        "salon_id": other_salon.id
                    }
                ]

                for wrong_scope in wrong_scopes:

                    self.assertEqual(
                        schedule_repo.get_working_hours(
                            **wrong_scope
                        ),
                        []
                    )

                    self.assertEqual(
                        schedule_repo.list_time_blocks(
                            **wrong_scope,
                            starts_at=at(8),
                            ends_at=at(16)
                        ),
                        []
                    )

                    with self.assertRaises(ValueError):
                        schedule_repo.replace_working_hours(
                            **wrong_scope,
                            day_of_week=0,
                            intervals=[]
                        )

                    self.assertFalse(
                        schedule_repo.delete_time_block(
                            **wrong_scope,
                            block_id=pause.id
                        )
                    )

                # Uklanjanje pauze
                self.assertTrue(
                    schedule_repo.delete_time_block(
                        **scope,
                        block_id=pause.id
                    )
                )

                blocks = schedule_repo.list_time_blocks(
                    **scope,
                    starts_at=at(8),
                    ends_at=at(16)
                )

                self.assertEqual(
                    [block.id for block in blocks],
                    [vacation.id]
                )

            finally:
                session.rollback()

        # Provjera da repository nije napravio commit
        with SessionLocal() as session:

            schedule_repo = ScheduleRepository(session)

            self.assertEqual(
                schedule_repo.get_working_hours(
                    tenant_id,
                    salon_id,
                    employee_id
                ),
                []
            )


if __name__ == "__main__":
    unittest.main()