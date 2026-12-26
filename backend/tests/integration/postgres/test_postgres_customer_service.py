import os
import unittest

from datetime import date, time, datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestCustomerServiceIntegration(unittest.TestCase):

    def setUp(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            TenantRepository,
            SalonRepository,
            EmployeeRepository,
            ServiceRepository,
            ScheduleRepository,
            ChannelRepository,
            CustomerRepository,
        )

        from services.postgres import CustomerService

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
        self.channel_repo = ChannelRepository(self.session)
        self.customer_repo = CustomerRepository(self.session)

        self.now = self.at(8, 45)

        self.customer_service = CustomerService(
            self.session,
            clock=lambda: self.now
        )

        self.tenant_a = self.tenant_repo.create(
            name="Customer Business A"
        )

        self.tenant_b = self.tenant_repo.create(
            name="Customer Business B"
        )

        self.salon_a, self.employee_a, self.service_a = (
            self.create_salon_setup(
                self.tenant_a.id,
                "Salon A"
            )
        )

        self.salon_b, self.employee_b, self.service_b = (
            self.create_salon_setup(
                self.tenant_b.id,
                "Salon B"
            )
        )

        self.channel = self.channel_repo.create(
            name="Shared Test Channel",
            provider="whapi",
            provider_channel_id=f"customer-test-{uuid4()}",
            phone_number="+38763000001",
            credential_ref="test-secret",
            channel_type="shared",
            status="active"
        )

        self.other_channel = self.channel_repo.create(
            name="Other Test Channel",
            provider="whapi",
            provider_channel_id=f"customer-test-{uuid4()}",
            phone_number="+38763000002",
            credential_ref="test-secret",
            channel_type="shared",
            status="active"
        )

        # Shared kanal koriste dva razlicita tenanta
        self.channel_repo.link_salon(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            channel_id=self.channel.id
        )

        self.channel_repo.link_salon(
            tenant_id=self.tenant_b.id,
            salon_id=self.salon_b.id,
            channel_id=self.channel.id
        )

        self.sender_scope = {
            "tenant_id": self.tenant_a.id,
            "salon_id": self.salon_a.id,
            "channel_id": self.channel.id,
            "sender_type": "lid",
            "sender": "123456789@lid"
        }

    @staticmethod
    def at(hour, minute=0):

        return datetime(
            2027, 1, 18,
            hour, minute,
            tzinfo=ZoneInfo("Europe/Sarajevo")
        )

    def create_salon_setup(
        self,
        tenant_id,
        name
    ):

        salon = self.salon_repo.create(
            tenant_id=tenant_id,
            name=name,
            city="Mostar",
            country="BA",
            currency="BAM",
            timezone="Europe/Sarajevo"
        )

        employee = self.employee_repo.create(
            tenant_id=tenant_id,
            salon_id=salon.id,
            name="Marko"
        )

        service = self.service_repo.create(
            tenant_id=tenant_id,
            salon_id=salon.id,
            name="Sisanje",
            duration_minutes=30,
            price=Decimal("20.00")
        )

        self.service_repo.assign_to_employee(
            tenant_id=tenant_id,
            salon_id=salon.id,
            employee_id=employee.id,
            service_id=service.id
        )

        self.schedule_repo.replace_working_hours(
            tenant_id=tenant_id,
            salon_id=salon.id,
            employee_id=employee.id,
            day_of_week=0,
            intervals=[
                (time(9), time(16))
            ]
        )

        return salon, employee, service

    def offer(
        self,
        hour=9,
        minute=0,
        other_tenant=False
    ):

        if other_tenant:

            tenant = self.tenant_b
            salon = self.salon_b
            employee = self.employee_b
            service = self.service_b

        else:

            tenant = self.tenant_a
            salon = self.salon_a
            employee = self.employee_a
            service = self.service_a

        availability = (
            self.customer_service
            .booking_service
            .availability_service
        )

        slots = availability.get_available_slots(
            tenant_id=tenant.id,
            salon_id=salon.id,
            employee_id=employee.id,
            service_id=service.id,
            start_date=date(2027, 1, 18),
            now=self.now
        )

        return next(
            slot
            for slot in slots
            if slot.starts_at == self.at(hour, minute)
        )

    def book(self, **overrides):

        values = dict(self.sender_scope)
        values.update(overrides)

        if "expected_slot" not in values:
            values["expected_slot"] = self.offer()

        return self.customer_service.book_for_sender(
            **values
        )

    def test_first_booking_and_existing_customer(self):

        from services.postgres import (
            CustomerNameRequiredError
        )

        self.assertIsNone(
            self.customer_service.find_customer(
                **self.sender_scope
            )
        )

        offer = self.offer()

        # Novi klijent mora unijeti ime
        with self.assertRaises(
            CustomerNameRequiredError
        ):

            self.book(
                expected_slot=offer
            )

        self.assertIsNone(
            self.customer_service.find_customer(
                **self.sender_scope
            )
        )

        first = self.book(
            expected_slot=offer,
            full_name="  Ivan   Maric  ",
            username="ivan.maric"
        )

        profile = self.customer_service.find_customer(
            **self.sender_scope
        )

        self.assertIsNotNone(profile)

        self.assertEqual(
            profile.full_name,
            "Ivan Maric"
        )

        self.assertEqual(
            profile.id,
            first.customer_id
        )

        self.assertFalse(profile.requires_name)

        self.assertIsNone(profile.phone_number)

        # Druga rezervacija bez ponovnog unosa imena
        second = self.book(
            expected_slot=self.offer(10)
        )

        self.assertEqual(
            first.customer_id,
            second.customer_id
        )

        # Postojece ime se ne prepisuje
        third = self.book(
            expected_slot=self.offer(11),
            full_name="Different Name"
        )

        self.assertEqual(
            third.customer_id,
            profile.id
        )

        updated = self.customer_service.find_customer(
            **self.sender_scope
        )

        self.assertEqual(
            updated.full_name,
            "Ivan Maric"
        )

        identities = self.customer_repo.list_identities(
            self.tenant_a.id,
            profile.id
        )

        self.assertEqual(len(identities), 1)

    def test_failed_booking_rolls_back_customer(self):

        from sqlalchemy import select, func

        from models import Customer

        from services.postgres import (
            SlotUnavailableError
        )

        original_offer = self.offer()

        # Prvi korisnik rezervira termin
        self.book(
            expected_slot=original_offer,
            full_name="First Customer"
        )

        # Drugi korisnik ima istu staru ponudu
        second_scope = {
            **self.sender_scope,
            "sender": "987654321@lid"
        }

        with self.assertRaises(
            SlotUnavailableError
        ):

            self.customer_service.book_for_sender(
                **second_scope,
                expected_slot=original_offer,
                full_name="Second Customer"
            )

        # Profil drugog korisnika nije ostao u bazi
        self.assertIsNone(
            self.customer_service.find_customer(
                **second_scope
            )
        )

        customer_count = self.session.scalar(
            select(func.count())
            .select_from(Customer)
            .where(
                Customer.tenant_id == self.tenant_a.id
            )
        )

        self.assertEqual(customer_count, 1)

        # Drugi korisnik moze odabrati novi termin
        result = (
            self.customer_service.book_for_sender(
                **second_scope,
                expected_slot=self.offer(10),
                full_name="Second Customer"
            )
        )

        self.assertEqual(
            result.status,
            "confirmed"
        )

    def test_customer_isolation_between_tenants(self):

        first = self.book(
            full_name="Ivan Maric"
        )

        other_scope = {
            **self.sender_scope,
            "tenant_id": self.tenant_b.id,
            "salon_id": self.salon_b.id
        }

        # Isti WhatsApp identitet kod drugog tenanta
        self.assertIsNone(
            self.customer_service.find_customer(
                **other_scope
            )
        )

        second = (
            self.customer_service.book_for_sender(
                **other_scope,
                expected_slot=self.offer(
                    other_tenant=True
                ),
                full_name="Ivan Maric"
            )
        )

        self.assertNotEqual(
            first.customer_id,
            second.customer_id
        )

        appointments_a = (
            self.customer_service
            .get_upcoming_appointments(
                **self.sender_scope
            )
        )

        appointments_b = (
            self.customer_service
            .get_upcoming_appointments(
                **other_scope
            )
        )

        self.assertEqual(
            [a.id for a in appointments_a],
            [first.id]
        )

        self.assertEqual(
            [a.id for a in appointments_b],
            [second.id]
        )

    def test_phone_identity_and_conflict(self):

        from services.postgres import (
            CustomerIdentityConflictError
        )

        phone_scope = {
            **self.sender_scope,
            "sender_type": "phone",
            "sender": "+38763123456"
        }

        first = (
            self.customer_service.book_for_sender(
                **phone_scope,
                expected_slot=self.offer(),
                full_name="Phone Customer"
            )
        )

        profile = self.customer_service.find_customer(
            **phone_scope
        )

        self.assertEqual(
            profile.id,
            first.customer_id
        )

        self.assertEqual(
            profile.phone_number,
            "+38763123456"
        )

        # Isti salon dobiva dodatni kanal
        self.channel_repo.link_salon(
            tenant_id=self.tenant_a.id,
            salon_id=self.salon_a.id,
            channel_id=self.other_channel.id
        )

        other_scope = {
            **phone_scope,
            "channel_id": self.other_channel.id
        }

        # Ne povezujemo automatski nepotvrdeni identitet
        with self.assertRaises(
            CustomerIdentityConflictError
        ):

            self.customer_service.book_for_sender(
                **other_scope,
                expected_slot=self.offer(10),
                full_name="Phone Customer"
            )

        self.assertIsNone(
            self.customer_service.find_customer(
                **other_scope
            )
        )

    def test_upcoming_appointments_and_cancellation(self):

        from services.postgres import (
            AppointmentNotFoundError
        )

        self.assertEqual(
            self.customer_service.get_upcoming_appointments(
                **self.sender_scope
            ),
            []
        )

        first = self.book(
            full_name="First Customer"
        )

        second = self.book(
            expected_slot=self.offer(10)
        )

        unknown_scope = {
            **self.sender_scope,
            "sender": "999999999@lid"
        }

        # Nepoznati korisnik ne moze otkazati termin
        with self.assertRaises(
            AppointmentNotFoundError
        ):

            self.customer_service.cancel_for_sender(
                **unknown_scope,
                appointment_id=first.id
            )

        another = (
            self.customer_service.book_for_sender(
                **unknown_scope,
                expected_slot=self.offer(11),
                full_name="Another Customer"
            )
        )

        # Postojeci klijent ne moze otkazati
        # rezervaciju drugog klijenta
        with self.assertRaises(
            AppointmentNotFoundError
        ):

            self.customer_service.cancel_for_sender(
                **self.sender_scope,
                appointment_id=another.id
            )

        cancelled = (
            self.customer_service.cancel_for_sender(
                **self.sender_scope,
                appointment_id=first.id
            )
        )

        self.assertEqual(
            cancelled.status,
            "cancelled"
        )

        upcoming = (
            self.customer_service
            .get_upcoming_appointments(
                **self.sender_scope
            )
        )

        self.assertEqual(
            [a.id for a in upcoming],
            [second.id]
        )

    def test_invalid_channel_identity_and_offer(self):

        from services.postgres import (
            CustomerChannelUnavailableError,
            InvalidCustomerIdentityError,
            InvalidBookingError,
        )

        other_scope = {
            **self.sender_scope,
            "channel_id": self.other_channel.id
        }

        # Kanal nije povezan sa salonom
        with self.assertRaises(
            CustomerChannelUnavailableError
        ):

            self.customer_service.find_customer(
                **other_scope
            )

        # Neispravan identitet
        with self.assertRaises(
            InvalidCustomerIdentityError
        ):

            self.book(
                sender_type="invalid",
                full_name="Test Customer"
            )

        # Ponuda pripada drugom poslovnom subjektu
        with self.assertRaises(
            InvalidBookingError
        ):

            self.book(
                expected_slot=self.offer(
                    other_tenant=True
                ),
                full_name="Test Customer"
            )

        # Deaktiviranje kanala
        self.channel_repo.set_status(
            self.channel.id,
            "inactive"
        )

        with self.assertRaises(
            CustomerChannelUnavailableError
        ):

            self.customer_service.find_customer(
                **self.sender_scope
            )

    def test_existing_customer_without_name(self):

        from services.postgres import (
            CustomerNameRequiredError
        )

        # Simulacija postojeceg nepotpunog
        # profila nakon migracije podataka
        customer = self.customer_repo.create(
            tenant_id=self.tenant_a.id
        )

        self.customer_repo.link_identity(
            tenant_id=self.tenant_a.id,
            customer_id=customer.id,
            channel_id=self.channel.id,
            identifier_type="lid",
            identifier_value=self.sender_scope["sender"]
        )

        profile = self.customer_service.find_customer(
            **self.sender_scope
        )

        self.assertTrue(profile.requires_name)

        with self.assertRaises(
            CustomerNameRequiredError
        ):

            self.book()

        result = self.book(
            full_name="Migrated Customer"
        )

        self.assertEqual(
            result.customer_id,
            customer.id
        )

        updated = self.customer_service.find_customer(
            **self.sender_scope
        )

        self.assertEqual(
            updated.full_name,
            "Migrated Customer"
        )

        self.assertFalse(updated.requires_name)

    def test_security_cross_tenant_cancellation_by_known_uuid(self):
        from services.postgres import AppointmentNotFoundError
        from models import Appointment
        victim = self.book(full_name="Victim Customer")
        other_scope = {**self.sender_scope, "tenant_id": self.tenant_b.id,
                       "salon_id": self.salon_b.id}
        own = self.customer_service.book_for_sender(**other_scope,
            expected_slot=self.offer(other_tenant=True), full_name="Other Customer")
        with self.assertRaises(AppointmentNotFoundError):
            self.customer_service.cancel_for_sender(**other_scope, appointment_id=victim.id)
        self.assertEqual(self.session.get(Appointment, victim.id).status, "confirmed")
        self.assertEqual([a.id for a in self.customer_service.get_upcoming_appointments(**other_scope)], [own.id])

    def test_security_cross_salon_and_unlinked_channel(self):
        from services.postgres import CustomerChannelUnavailableError
        victim = self.book(full_name="Victim Customer")
        for overrides in ({"salon_id": self.salon_b.id},
                          {"channel_id": self.other_channel.id}):
            scope = {**self.sender_scope, **overrides}
            with self.subTest(overrides=overrides):
                with self.assertRaises(CustomerChannelUnavailableError):
                    self.customer_service.get_upcoming_appointments(**scope)
                with self.assertRaises(CustomerChannelUnavailableError):
                    self.customer_service.cancel_for_sender(**scope, appointment_id=victim.id)
        self.assertEqual([a.id for a in self.customer_service.get_upcoming_appointments(**self.sender_scope)], [victim.id])

    def test_security_sql_metacharacters_are_data(self):
        from sqlalchemy import select, func
        from models import Customer
        # Legitimate punctuation must not be interpreted as SQL or change another row.
        name = "O'Connor; -- Test"
        first = self.book(full_name=name)
        second_scope = {**self.sender_scope, "sender": "987654321@lid"}
        second = self.customer_service.book_for_sender(**second_scope,
            expected_slot=self.offer(10), full_name="Second Customer")
        self.assertNotEqual(first.customer_id, second.customer_id)
        self.assertEqual(self.customer_service.find_customer(**self.sender_scope).full_name, name)
        self.assertEqual(self.customer_service.find_customer(**second_scope).full_name, "Second Customer")
        self.assertEqual(self.session.scalar(select(func.count()).select_from(Customer)
            .where(Customer.tenant_id == self.tenant_a.id)), 2)

    def test_customer_service_does_not_commit(self):

        from core.database import SessionLocal

        from repositories.postgres import (
            CustomerRepository,
            AppointmentRepository,
        )

        # BSUID identitet
        result = self.book(
            sender_type="bsuid",
            sender="test-bsuid-123",
            full_name="BSUID Customer"
        )

        # Podaci nisu vidljivi drugoj transakciji
        with SessionLocal() as other_session:

            customers = CustomerRepository(
                other_session
            )

            appointments = AppointmentRepository(
                other_session
            )

            self.assertIsNone(
                customers.get_by_id(
                    result.tenant_id,
                    result.customer_id
                )
            )

            self.assertIsNone(
                appointments.get_by_id(
                    result.tenant_id,
                    result.salon_id,
                    result.id
                )
            )

        # Ponistavanje klijenta i rezervacije
        self.session.rollback()

        with SessionLocal() as other_session:

            customers = CustomerRepository(
                other_session
            )

            appointments = AppointmentRepository(
                other_session
            )

            self.assertIsNone(
                customers.get_by_id(
                    result.tenant_id,
                    result.customer_id
                )
            )

            self.assertIsNone(
                appointments.get_by_id(
                    result.tenant_id,
                    result.salon_id,
                    result.id
                )
            )


if __name__ == "__main__":
    unittest.main()