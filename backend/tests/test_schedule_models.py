import os
import unittest

from datetime import datetime, date, time, timezone


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestScheduleModels(unittest.TestCase):

    def test_schedule_constraints(self):
        from sqlalchemy.exc import IntegrityError

        from core.database import SessionLocal

        from models import (
            Tenant,
            Salon,
            Employee,
            WorkingHours,
            ScheduleOverride,
            TimeBlock,
        )

        with SessionLocal() as session:
            try:
                tenant = Tenant(name="Schedule Test Business")

                salon = Salon(
                    tenant=tenant,
                    name="Test Salon",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                session.add_all([tenant, salon])
                session.flush()

                employee = Employee(
                    salon_id=salon.id,
                    name="Marko"
                )

                session.add(employee)
                session.flush()

                # Ispravno redovno radno vrijeme
                working_hours = WorkingHours(
                    employee_id=employee.id,
                    day_of_week=0,
                    start_time=time(8, 0),
                    end_time=time(16, 0)
                )

                # Izmjena smjene
                override = ScheduleOverride(
                    employee_id=employee.id,
                    date=date(2027, 1, 4),
                    start_time=time(12, 0),
                    end_time=time(20, 0),
                    is_day_off=False
                )

                # Slobodan dan
                day_off = ScheduleOverride(
                    employee_id=employee.id,
                    date=date(2027, 1, 5),
                    is_day_off=True
                )

                # Pauza
                time_block = TimeBlock(
                    employee_id=employee.id,
                    starts_at=datetime(
                        2027, 1, 4, 13, 0,
                        tzinfo=timezone.utc
                    ),
                    ends_at=datetime(
                        2027, 1, 4, 13, 30,
                        tzinfo=timezone.utc
                    ),
                    block_type="break"
                )

                session.add_all([
                    working_hours,
                    override,
                    day_off,
                    time_block
                ])

                session.flush()

                self.assertIsNotNone(working_hours.id)
                self.assertIsNotNone(override.id)
                self.assertTrue(day_off.is_day_off)
                self.assertIsNotNone(time_block.id)

                invalid_records = [
                    (
                        "Invalid weekday",
                        WorkingHours(
                            employee_id=employee.id,
                            day_of_week=7,
                            start_time=time(8, 0),
                            end_time=time(16, 0)
                        )
                    ),
                    (
                        "Invalid working hours",
                        WorkingHours(
                            employee_id=employee.id,
                            day_of_week=1,
                            start_time=time(16, 0),
                            end_time=time(8, 0)
                        )
                    ),
                    (
                        "Duplicate schedule override",
                        ScheduleOverride(
                            employee_id=employee.id,
                            date=date(2027, 1, 4),
                            is_day_off=True
                        )
                    ),
                    (
                        "Day off with working hours",
                        ScheduleOverride(
                            employee_id=employee.id,
                            date=date(2027, 1, 6),
                            is_day_off=True,
                            start_time=time(8, 0),
                            end_time=time(16, 0)
                        )
                    ),
                    (
                        "Missing override working hours",
                        ScheduleOverride(
                            employee_id=employee.id,
                            date=date(2027, 1, 7),
                            is_day_off=False
                        )
                    ),
                    (
                        "Invalid block interval",
                        TimeBlock(
                            employee_id=employee.id,
                            starts_at=datetime(
                                2027, 1, 4, 15, 0,
                                tzinfo=timezone.utc
                            ),
                            ends_at=datetime(
                                2027, 1, 4, 14, 0,
                                tzinfo=timezone.utc
                            ),
                            block_type="break"
                        )
                    ),
                    (
                        "Invalid block type",
                        TimeBlock(
                            employee_id=employee.id,
                            starts_at=datetime(
                                2027, 1, 4, 13, 0,
                                tzinfo=timezone.utc
                            ),
                            ends_at=datetime(
                                2027, 1, 4, 14, 0,
                                tzinfo=timezone.utc
                            ),
                            block_type="invalid"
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