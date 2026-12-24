import os
import unittest

from datetime import date, time, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from uuid import uuid4


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestBookingServiceIntegration(unittest.TestCase):

    def setUp(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            EmployeeRepository,
            ServiceRepository,
            ScheduleRepository,
            CustomerRepository,
            ChannelRepository,
            AppointmentRepository,
        )

        from services.postgres import BookingService

        self.session = SessionLocal()

        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)

        self.assertEqual(
            self.session.execute(
                text("SELECT current_database()")
            ).scalar_one(),
            "reservix_dev"
        )

        self.tenant_repo = TenantRepository(self.session)
        self.salon_repo = SalonRepository(self.session)
        self.employee_repo = EmployeeRepository(self.session)
        self.service_repo = ServiceRepository(self.session)
        self.schedule_repo = ScheduleRepository(self.session)
        self.customer_repo = CustomerRepository(self.session)
        self.channel_repo = ChannelRepository(self.session)

        self.appointment_repo = AppointmentRepository(
            self.session
        )

        self.now = self.at(8, 45)

        self.booking_service = BookingService(
            self.session,
            clock=lambda: self.now
        )

        self.tenant = self.tenant_repo.create(
            name="Booking Service Business"
        )

        self.other_tenant = self.tenant_repo.create(
            name="Other Business"
        )

        self.salon = self.salon_repo.create(
            tenant_id=self.tenant.id,
            name="Booking Salon",
            city="Mostar",
            country="BA",
            currency="BAM",
            timezone="Europe/Sarajevo"
        )

        self.ivan = self.employee_repo.create(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            name="Ivan"
        )

        self.marko = self.employee_repo.create(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            name="Marko"
        )

        self.service = self.service_repo.create(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            name="Sisanje",
            duration_minutes=30,
            price=Decimal("15.00")
        )

        # Ivan koristi standardnu konfiguraciju
        self.service_repo.assign_to_employee(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            employee_id=self.ivan.id,
            service_id=self.service.id
        )

        # Marko ima individualnu konfiguraciju
        self.service_repo.assign_to_employee(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            employee_id=self.marko.id,
            service_id=self.service.id,
            custom_duration_minutes=45,
            custom_price=Decimal("20.00")
        )

        # Radno vrijeme ponedjeljkom
        for employee in [self.ivan, self.marko]:

            self.schedule_repo.replace_working_hours(
                tenant_id=self.tenant.id,
                salon_id=self.salon.id,
                employee_id=employee.id,
                day_of_week=0,
                intervals=[
                    (time(9), time(16))
                ]
            )

        self.customer = self.customer_repo.create(
            tenant_id=self.tenant.id,
            full_name="Petar Maric"
        )

        self.another_customer = self.customer_repo.create(
            tenant_id=self.tenant.id,
            full_name="Ivan Juric"
        )

        self.other_customer = self.customer_repo.create(
            tenant_id=self.other_tenant.id,
            full_name="Other Customer"
        )

        self.scope = {
            "tenant_id": self.tenant.id,
            "salon_id": self.salon.id,
            "service_id": self.service.id
        }

    @staticmethod
    def at(hour, minute=0, day=18):

        return datetime(
            2027, 1, day,
            hour, minute,
            tzinfo=ZoneInfo("Europe/Sarajevo")
        )

    def book(self, **overrides):

        values = {
            **self.scope,
            "employee_id": self.marko.id,
            "customer_id": self.customer.id,
            "starts_at": self.at(9),
            "source": "admin"
        }

        values.update(overrides)

        return self.booking_service.book(
            **values
        )

    def get_offer(
        self,
        employee_id=None,
        starts_at=None
    ):

        if employee_id is None:
            employee_id = self.marko.id

        if starts_at is None:
            starts_at = self.at(9)

        slots = (
            self.booking_service
            .availability_service
            .get_available_slots(
                **self.scope,
                employee_id=employee_id,
                start_date=date(2027, 1, 18),
                now=self.now
            )
        )

        return next(
            slot
            for slot in slots
            if slot.starts_at == starts_at
        )

    def create_channel(self):

        return self.channel_repo.create(
            name="Test Booking Channel",
            provider="whapi",
            provider_channel_id=(
                f"booking-test-{uuid4()}"
            ),
            phone_number="+38763000001",
            credential_ref="test-secret",
            channel_type="shared",
            status="active"
        )

    def test_booking_uses_effective_configuration(self):

        # Markova individualna cijena i trajanje
        result = self.book()

        self.assertEqual(
            result.status,
            "confirmed"
        )

        self.assertEqual(
            result.price,
            Decimal("20.00")
        )

        self.assertEqual(
            result.currency,
            "BAM"
        )

        self.assertEqual(
            result.starts_at,
            self.at(9)
        )

        self.assertEqual(
            result.ends_at,
            self.at(9, 45)
        )

        # Ivan koristi standardnu konfiguraciju
        second = self.book(
            employee_id=self.ivan.id,
            customer_id=self.another_customer.id
        )

        self.assertEqual(
            second.price,
            Decimal("15.00")
        )

        self.assertEqual(
            second.ends_at,
            self.at(9, 30)
        )

        # Provjera stvarnog zapisa u bazi
        stored = self.appointment_repo.get_by_id(
            self.tenant.id,
            self.salon.id,
            result.id
        )

        self.assertIsNotNone(stored)

        self.assertEqual(
            stored.customer_id,
            self.customer.id
        )

    def test_unavailable_slots_are_rejected(self):

        from services.postgres import (
            SlotUnavailableError
        )

        self.book()

        # Termin se preklapa s postojecom rezervacijom
        with self.assertRaises(SlotUnavailableError):

            self.book(
                starts_at=self.at(9, 15)
            )

        # Pauza djelatnika
        self.schedule_repo.create_time_block(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            employee_id=self.marko.id,
            starts_at=self.at(10),
            ends_at=self.at(10, 30),
            block_type="break"
        )

        with self.assertRaises(SlotUnavailableError):

            self.book(
                starts_at=self.at(10)
            )

        # Termin izvan radnog vremena
        with self.assertRaises(SlotUnavailableError):

            self.book(
                starts_at=self.at(16)
            )

        # Termin u proslosti
        with self.assertRaises(SlotUnavailableError):

            self.book(
                starts_at=self.at(8)
            )

        # Djelatnik ne radi utorkom
        with self.assertRaises(SlotUnavailableError):

            self.book(
                starts_at=self.at(9, day=19)
            )

        # Termin nije na predvidjenom razmaku
        with self.assertRaises(SlotUnavailableError):

            self.book(
                starts_at=self.at(11, 7)
            )

        # Termin nakon pauze je dostupan
        result = self.book(
            starts_at=self.at(10, 30)
        )

        self.assertEqual(
            result.ends_at,
            self.at(11, 15)
        )

    def test_changed_offer_requires_confirmation(self):

        from services.postgres import (
            BookingOfferChangedError
        )

        old_offer = self.get_offer()

        self.assertEqual(
            old_offer.price,
            Decimal("20.00")
        )

        # Administrator mijenja cijenu i trajanje
        self.service_repo.assign_to_employee(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            employee_id=self.marko.id,
            service_id=self.service.id,
            custom_duration_minutes=30,
            custom_price=Decimal("25.00")
        )

        # Stara ponuda vise nije valjana
        with self.assertRaises(BookingOfferChangedError):

            self.book(
                expected_slot=old_offer
            )

        # Dohvacanje nove ponude
        new_offer = self.get_offer()

        self.assertEqual(
            new_offer.price,
            Decimal("25.00")
        )

        result = self.book(
            expected_slot=new_offer
        )

        self.assertEqual(
            result.price,
            Decimal("25.00")
        )

        self.assertEqual(
            result.ends_at,
            self.at(9, 30)
        )

    def test_cancellation_and_rebooking(self):

        from services.postgres import (
            CancellationNotAllowedError
        )

        result = self.book()

        cancelled = self.booking_service.cancel(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            appointment_id=result.id,
            customer_id=self.customer.id
        )

        self.assertEqual(
            cancelled.status,
            "cancelled"
        )

        self.assertEqual(
            cancelled.cancelled_at,
            self.now
        )

        # Ponovljeno otkazivanje
        with self.assertRaises(
            CancellationNotAllowedError
        ):

            self.booking_service.cancel(
                tenant_id=self.tenant.id,
                salon_id=self.salon.id,
                appointment_id=result.id
            )

        # Otkazani termin moze ponovno biti rezerviran
        replacement = self.book(
            customer_id=self.another_customer.id
        )

        self.assertNotEqual(
            replacement.id,
            result.id
        )

        self.assertEqual(
            replacement.starts_at,
            result.starts_at
        )

        # Termin koji je vec zapoceo
        self.now = self.at(9, 1)

        with self.assertRaises(
            CancellationNotAllowedError
        ):

            self.booking_service.cancel(
                tenant_id=self.tenant.id,
                salon_id=self.salon.id,
                appointment_id=replacement.id
            )

    def test_customer_scope_and_upcoming_appointments(self):

        from services.postgres import (
            InvalidBookingError,
            AppointmentNotFoundError,
            SlotUnavailableError,
        )

        first = self.book()

        second = self.book(
            starts_at=self.at(10)
        )

        # Rezervacija drugog klijenta
        self.book(
            starts_at=self.at(11),
            customer_id=self.another_customer.id
        )

        appointments = (
            self.booking_service.get_upcoming_appointments(
                tenant_id=self.tenant.id,
                customer_id=self.customer.id
            )
        )

        self.assertEqual(
            [appointment.id for appointment in appointments],
            [first.id, second.id]
        )

        # Klijent drugog poslovnog subjekta
        with self.assertRaises(InvalidBookingError):

            self.book(
                starts_at=self.at(12),
                customer_id=self.other_customer.id
            )

        # Pokusaj rezerviranja kod tudjeg tenanta
        with self.assertRaises(SlotUnavailableError):

            self.book(
                tenant_id=self.other_tenant.id,
                starts_at=self.at(12)
            )

        # Korisnik ne moze otkazati tudji termin
        with self.assertRaises(AppointmentNotFoundError):

            self.booking_service.cancel(
                tenant_id=self.tenant.id,
                salon_id=self.salon.id,
                appointment_id=first.id,
                customer_id=self.another_customer.id
            )

        # Drugi tenant ne moze otkazati termin
        with self.assertRaises(AppointmentNotFoundError):

            self.booking_service.cancel(
                tenant_id=self.other_tenant.id,
                salon_id=self.salon.id,
                appointment_id=first.id
            )

        # Otkazana rezervacija nestaje iz buducih termina
        self.booking_service.cancel(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            appointment_id=first.id,
            customer_id=self.customer.id
        )

        appointments = (
            self.booking_service.get_upcoming_appointments(
                tenant_id=self.tenant.id,
                customer_id=self.customer.id
            )
        )

        self.assertEqual(
            [appointment.id for appointment in appointments],
            [second.id]
        )

        self.assertEqual(
            self.booking_service.get_upcoming_appointments(
                tenant_id=self.other_tenant.id,
                customer_id=self.customer.id
            ),
            []
        )

    def test_whatsapp_booking_requires_valid_channel_and_offer(self):

        from services.postgres import (
            InvalidBookingError
        )

        channel = self.create_channel()

        offer = self.get_offer()

        # WhatsApp rezervacija bez kanala
        with self.assertRaises(InvalidBookingError):

            self.book(
                source="whatsapp",
                expected_slot=offer
            )

        # Kanal nije povezan sa salonom
        with self.assertRaises(InvalidBookingError):

            self.book(
                source="whatsapp",
                channel_id=channel.id,
                expected_slot=offer
            )

        self.channel_repo.link_salon(
            tenant_id=self.tenant.id,
            salon_id=self.salon.id,
            channel_id=channel.id
        )

        # WhatsApp rezervacija bez potvrdene ponude
        with self.assertRaises(InvalidBookingError):

            self.book(
                source="whatsapp",
                channel_id=channel.id
            )

        # Ispravna WhatsApp rezervacija
        result = self.book(
            source="whatsapp",
            channel_id=channel.id,
            expected_slot=offer
        )

        self.assertEqual(
            result.source,
            "whatsapp"
        )

        self.assertEqual(
            result.channel_id,
            channel.id
        )

        # Deaktiviranje WhatsApp kanala
        self.channel_repo.set_status(
            channel.id,
            "inactive"
        )

        another_offer = self.get_offer(
            starts_at=self.at(11)
        )

        with self.assertRaises(InvalidBookingError):

            self.book(
                source="whatsapp",
                channel_id=channel.id,
                starts_at=self.at(11),
                expected_slot=another_offer
            )

    def test_booking_service_does_not_commit(self):

        from core.database import SessionLocal
        from repositories.postgres import (
            AppointmentRepository
        )

        result = self.book()

        # Druga DB sesija ne smije vidjeti
        # rezervaciju prije commita.
        with SessionLocal() as other_session:

            repository = AppointmentRepository(
                other_session
            )

            self.assertIsNone(
                repository.get_by_id(
                    result.tenant_id,
                    result.salon_id,
                    result.id
                )
            )

        # Rollback glavne transakcije
        self.session.rollback()

        with SessionLocal() as other_session:

            repository = AppointmentRepository(
                other_session
            )

            self.assertIsNone(
                repository.get_by_id(
                    result.tenant_id,
                    result.salon_id,
                    result.id
                )
            )


    def test_packed_off_grid_whatsapp_offer_is_bookable(self):
        from services.postgres import SlotUnavailableError
        self.schedule_repo.create_time_block(
            tenant_id=self.tenant.id, salon_id=self.salon.id,
            employee_id=self.marko.id, starts_at=self.at(10),
            ends_at=self.at(10,20), block_type='break')
        slots = self.booking_service.availability_service.get_available_slots(
            **self.scope, employee_id=self.marko.id,
            start_date=self.now.date(), now=self.now, packed=True)
        self.assertEqual([slot.starts_at for slot in slots[:3]],
                         [self.at(9), self.at(10,20), self.at(11,5)])
        offer = slots[1]
        channel = self.create_channel()
        self.channel_repo.link_salon(tenant_id=self.tenant.id,
            salon_id=self.salon.id, channel_id=channel.id)
        result = self.book(starts_at=offer.starts_at, source='whatsapp',
                           channel_id=channel.id, expected_slot=offer)
        self.assertEqual(result.ends_at, self.at(11,5))
        with self.assertRaises(SlotUnavailableError):
            self.book(starts_at=offer.starts_at, source='whatsapp',
                      channel_id=channel.id, expected_slot=offer,
                      customer_id=self.another_customer.id)

    def test_existing_offer_survives_grid_shift_after_cancellation(self):
        existing = self.book(starts_at=self.at(10))
        slots = self.booking_service.availability_service.get_available_slots(
            **self.scope, employee_id=self.marko.id,
            start_date=self.now.date(), now=self.now, packed=True)
        offer = next(slot for slot in slots if slot.starts_at == self.at(10,45))
        self.booking_service.cancel(tenant_id=self.tenant.id,
            salon_id=self.salon.id, appointment_id=existing.id)
        refreshed = self.booking_service.availability_service.get_available_slots(
            **self.scope, employee_id=self.marko.id,
            start_date=self.now.date(), now=self.now, packed=True)
        self.assertNotIn(offer.starts_at,[slot.starts_at for slot in refreshed])
        result = self.book(starts_at=offer.starts_at, expected_slot=offer,
                           customer_id=self.another_customer.id)
        self.assertEqual(result.starts_at, offer.starts_at)
        self.assertEqual(result.ends_at, offer.ends_at)


if __name__ == "__main__":
    unittest.main()