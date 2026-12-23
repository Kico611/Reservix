import os
import unittest

from datetime import date, time, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestAvailabilityServiceIntegration(unittest.TestCase):

    def test_availability_service(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            EmployeeRepository,
            ServiceRepository,
            ScheduleRepository,
            CustomerRepository,
            AppointmentRepository,
        )

        from services.postgres import (
            AvailabilityService
        )

        salon_timezone = ZoneInfo(
            "Europe/Sarajevo"
        )

        def local_at(hour, minute=0, day=18):

            return datetime(
                2027, 1, day,
                hour, minute,
                tzinfo=salon_timezone
            )

        def slot_times(slots):

            return [
                slot.local_start.strftime("%H:%M")
                for slot in slots
            ]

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
                schedule_repo = ScheduleRepository(session)
                customer_repo = CustomerRepository(session)

                appointment_repo = AppointmentRepository(
                    session
                )

                availability_service = AvailabilityService(
                    salon_repository=salon_repo,
                    service_repository=service_repo,
                    schedule_repository=schedule_repo,
                    appointment_repository=appointment_repo
                )

                tenant = tenant_repo.create(
                    name="Availability Business"
                )

                other_tenant = tenant_repo.create(
                    name="Other Business"
                )

                salon = salon_repo.create(
                    tenant_id=tenant.id,
                    name="Availability Salon",
                    city="Mostar",
                    country="BA",
                    currency="BAM",
                    timezone="Europe/Sarajevo"
                )

                ivan = employee_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    name="Ivan"
                )

                marko = employee_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    name="Marko"
                )

                service = service_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    name="Sisanje",
                    duration_minutes=30,
                    price=Decimal("15.00")
                )

                # Ivan koristi standardnu konfiguraciju
                service_repo.assign_to_employee(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    employee_id=ivan.id,
                    service_id=service.id
                )

                # Marko ima individualno trajanje i cijenu
                service_repo.assign_to_employee(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    employee_id=marko.id,
                    service_id=service.id,
                    custom_duration_minutes=45,
                    custom_price=Decimal("20.00")
                )

                # Radno vrijeme oba djelatnika
                for employee in [ivan, marko]:

                    for weekday in [0, 1]:

                        schedule_repo.replace_working_hours(
                            tenant_id=tenant.id,
                            salon_id=salon.id,
                            employee_id=employee.id,
                            day_of_week=weekday,
                            intervals=[
                                (time(9), time(11))
                            ]
                        )

                # Ivanova pauza u ponedjeljak
                schedule_repo.create_time_block(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    employee_id=ivan.id,
                    starts_at=local_at(9, 30),
                    ends_at=local_at(10),
                    block_type="break"
                )

                customer = customer_repo.create(
                    tenant_id=tenant.id,
                    full_name="Petar Maric"
                )

                # Postojeca rezervacija kod Ivana
                appointment = appointment_repo.create(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    employee_id=ivan.id,
                    service_id=service.id,
                    customer_id=customer.id,
                    starts_at=local_at(10),
                    ends_at=local_at(10, 30),
                    price=Decimal("15.00"),
                    currency="BAM",
                    source="admin"
                )

                scope = {
                    "tenant_id": tenant.id,
                    "salon_id": salon.id,
                    "service_id": service.id
                }

                monday = date(2027, 1, 18)
                tuesday = date(2027, 1, 19)

                # Dostupnost Ivana
                ivan_slots = (
                    availability_service.get_available_slots(
                        **scope,
                        employee_id=ivan.id,
                        start_date=monday,
                        now=local_at(8, 45)
                    )
                )

                self.assertEqual(
                    slot_times(ivan_slots),
                    ["09:00", "10:30"]
                )

                for slot in ivan_slots:

                    self.assertEqual(
                        slot.duration_minutes,
                        30
                    )

                    self.assertEqual(
                        slot.price,
                        Decimal("15.00")
                    )

                # Dostupnost Marka
                marko_slots = (
                    availability_service.get_available_slots(
                        **scope,
                        employee_id=marko.id,
                        start_date=monday,
                        now=local_at(8, 45)
                    )
                )

                self.assertEqual(
                    slot_times(marko_slots),
                    [
                        "09:00",
                        "09:15",
                        "09:30",
                        "09:45",
                        "10:00",
                        "10:15"
                    ]
                )

                for slot in marko_slots:

                    self.assertEqual(
                        slot.duration_minutes,
                        45
                    )

                    self.assertEqual(
                        slot.price,
                        Decimal("20.00")
                    )

                # Provjera UTC i lokalnog vremena
                first_slot = marko_slots[0]

                self.assertEqual(
                    first_slot.starts_at.hour,
                    8
                )

                self.assertEqual(
                    first_slot.local_start.hour,
                    9
                )

                # Bilo koji djelatnik
                all_slots = (
                    availability_service.get_available_slots(
                        **scope,
                        start_date=monday,
                        now=local_at(8, 45)
                    )
                )

                self.assertEqual(
                    len(all_slots),
                    8
                )

                self.assertEqual(
                    {
                        slot.employee_id
                        for slot in all_slots
                    },
                    {ivan.id, marko.id}
                )

                # Posebna smjena kod Ivana u utorak
                schedule_repo.set_override(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    employee_id=ivan.id,
                    target_date=tuesday,
                    start_time=time(12),
                    end_time=time(13)
                )

                # Marko ne radi u utorak
                schedule_repo.set_override(
                    tenant_id=tenant.id,
                    salon_id=salon.id,
                    employee_id=marko.id,
                    target_date=tuesday,
                    is_day_off=True
                )

                tuesday_slots = (
                    availability_service.get_available_slots(
                        **scope,
                        start_date=tuesday,
                        now=local_at(8, 45)
                    )
                )

                self.assertEqual(
                    slot_times(tuesday_slots),
                    [
                        "12:00",
                        "12:15",
                        "12:30"
                    ]
                )

                self.assertTrue(
                    all(
                        slot.employee_id == ivan.id
                        for slot in tuesday_slots
                    )
                )

                # Pretrazivanje vise dana
                multiple_days = (
                    availability_service.get_available_slots(
                        **scope,
                        start_date=monday,
                        end_date=tuesday,
                        now=local_at(8, 45)
                    )
                )

                self.assertEqual(
                    len(multiple_days),
                    11
                )

                # Otkazivanje postojece rezervacije
                appointment_repo.cancel(
                    tenant.id,
                    salon.id,
                    appointment.id
                )

                ivan_slots = (
                    availability_service.get_available_slots(
                        **scope,
                        employee_id=ivan.id,
                        start_date=monday,
                        now=local_at(8, 45)
                    )
                )

                self.assertEqual(
                    slot_times(ivan_slots),
                    [
                        "09:00",
                        "10:00",
                        "10:15",
                        "10:30"
                    ]
                )

                # Uklanjanje proslih termina
                future_slots = (
                    availability_service.get_available_slots(
                        **scope,
                        employee_id=ivan.id,
                        start_date=monday,
                        now=local_at(10, 7)
                    )
                )

                self.assertEqual(
                    slot_times(future_slots),
                    [
                        "10:15",
                        "10:30"
                    ]
                )

                # Prosli datum
                self.assertEqual(
                    availability_service.get_available_slots(
                        **scope,
                        start_date=date(2027, 1, 17),
                        now=local_at(8, 45)
                    ),
                    []
                )

                # Izolacija poslovnih subjekata
                self.assertEqual(
                    availability_service.get_available_slots(
                        tenant_id=other_tenant.id,
                        salon_id=salon.id,
                        service_id=service.id,
                        start_date=monday,
                        now=local_at(8, 45)
                    ),
                    []
                )

                # Deaktiviranje djelatnika
                employee_repo.set_active(
                    tenant.id,
                    salon.id,
                    marko.id,
                    False
                )

                self.assertEqual(
                    availability_service.get_available_slots(
                        **scope,
                        employee_id=marko.id,
                        start_date=monday,
                        now=local_at(8, 45)
                    ),
                    []
                )

                # Deaktiviranje usluge
                service_repo.set_active(
                    tenant.id,
                    salon.id,
                    service.id,
                    False
                )

                self.assertEqual(
                    availability_service.get_available_slots(
                        **scope,
                        start_date=monday,
                        now=local_at(8, 45)
                    ),
                    []
                )

                # Neispravan raspon datuma
                with self.assertRaises(ValueError):

                    availability_service.get_available_slots(
                        **scope,
                        start_date=tuesday,
                        end_date=monday
                    )

                # Prevelik raspon datuma
                with self.assertRaises(ValueError):

                    availability_service.get_available_slots(
                        **scope,
                        start_date=monday,
                        end_date=date(2027, 3, 1)
                    )

            finally:
                session.rollback()


if __name__ == "__main__":
    unittest.main()