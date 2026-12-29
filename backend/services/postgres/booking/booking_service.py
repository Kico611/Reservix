from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Callable
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models import Appointment

from repositories.postgres import (
    SalonRepository,
    ServiceRepository,
    ScheduleRepository,
    CustomerRepository,
    AppointmentRepository,
)

from services.postgres.booking.availability_service import (
    AvailabilityService,
    AvailableSlot,
    to_utc,
)

from services.postgres.booking.exceptions import (
    InvalidBookingError,
    SlotUnavailableError,
    BookingOfferChangedError,
    AppointmentNotFoundError,
    CancellationNotAllowedError,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class BookingResult:

    id: UUID
    tenant_id: UUID
    salon_id: UUID
    employee_id: UUID
    service_id: UUID
    customer_id: UUID
    channel_id: UUID | None

    starts_at: datetime
    ends_at: datetime

    price: Decimal | None
    currency: str
    status: str
    source: str

    cancelled_at: datetime | None

    @classmethod
    def from_model(
        cls,
        appointment: Appointment
    ) -> "BookingResult":

        return cls(
            id=appointment.id,
            tenant_id=appointment.tenant_id,
            salon_id=appointment.salon_id,
            employee_id=appointment.employee_id,
            service_id=appointment.service_id,
            customer_id=appointment.customer_id,
            channel_id=appointment.channel_id,
            starts_at=appointment.starts_at,
            ends_at=appointment.ends_at,
            price=appointment.price,
            currency=appointment.currency,
            status=appointment.status,
            source=appointment.source,
            cancelled_at=appointment.cancelled_at
        )


class BookingService:

    ALLOWED_SOURCES = {
        "whatsapp",
        "admin"
    }

    def __init__(
        self,
        session: Session,
        clock: Callable[[], datetime] = utc_now
    ):

        self.session = session
        self.clock = clock

        self.salon_repository = SalonRepository(
            session
        )

        self.service_repository = ServiceRepository(
            session
        )

        self.schedule_repository = ScheduleRepository(
            session
        )

        self.customer_repository = CustomerRepository(
            session
        )

        self.appointment_repository = (
            AppointmentRepository(session)
        )

        self.availability_service = AvailabilityService(
            salon_repository=self.salon_repository,
            service_repository=self.service_repository,
            schedule_repository=self.schedule_repository,
            appointment_repository=self.appointment_repository
        )

    def _now(self) -> datetime:

        return to_utc(self.clock())

    @staticmethod
    def _validate_expected_slot(
        expected_slot: AvailableSlot,
        actual_slot: AvailableSlot
    ):

        expected_scope = (
            expected_slot.tenant_id,
            expected_slot.salon_id,
            expected_slot.employee_id,
            expected_slot.service_id,
            expected_slot.starts_at
        )

        actual_scope = (
            actual_slot.tenant_id,
            actual_slot.salon_id,
            actual_slot.employee_id,
            actual_slot.service_id,
            actual_slot.starts_at
        )

        if expected_scope != actual_scope:

            raise InvalidBookingError(
                "Selected slot does not match booking request"
            )

        if (
            expected_slot.ends_at != actual_slot.ends_at
            or expected_slot.duration_minutes
            != actual_slot.duration_minutes
            or expected_slot.price != actual_slot.price
            or expected_slot.currency != actual_slot.currency
        ):

            raise BookingOfferChangedError(
                "Appointment price or duration has changed"
            )

    @staticmethod
    def _is_overlap_error(
        error: IntegrityError
    ) -> bool:

        original_error = error.orig

        sqlstate = getattr(
            original_error,
            "sqlstate",
            None
        )

        diagnostics = getattr(
            original_error,
            "diag",
            None
        )

        constraint_name = getattr(
            diagnostics,
            "constraint_name",
            None
        )

        return (
            sqlstate == "23P01"
            and constraint_name
            == "ex_appointments_employee_overlap"
        )

    def book(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        service_id: UUID,
        customer_id: UUID,
        starts_at: datetime,
        source: str,
        channel_id: UUID | None = None,
        notes: str | None = None,
        expected_slot: AvailableSlot | None = None
    ) -> BookingResult:

        if source not in self.ALLOWED_SOURCES:

            raise InvalidBookingError(
                "Invalid booking source"
            )

        if source == "whatsapp":

            if channel_id is None:

                raise InvalidBookingError(
                    "WhatsApp channel is required"
                )

            if expected_slot is None:

                raise InvalidBookingError(
                    "Confirmed slot offer is required"
                )

        try:

            starts_at = to_utc(starts_at)

        except ValueError as exc:

            raise InvalidBookingError(
                "Invalid appointment datetime"
            ) from exc

        # Zakljucavanje mora prethoditi provjeri dostupnosti.
        employee = self.appointment_repository.lock_employee(
            tenant_id,
            salon_id,
            employee_id
        )

        if employee is None or not employee.is_active:

            raise SlotUnavailableError(
                "Employee is not available"
            )

        now = self._now()

        if starts_at < now:

            raise SlotUnavailableError(
                "Appointment is in the past"
            )

        salon = self.salon_repository.get_by_id(
            tenant_id,
            salon_id
        )

        if salon is None or not salon.is_active:

            raise SlotUnavailableError(
                "Salon is not available"
            )

        customer = self.customer_repository.get_by_id(
            tenant_id,
            customer_id
        )

        if customer is None:

            raise InvalidBookingError(
                "Customer not found"
            )

        salon_timezone = ZoneInfo(
            salon.timezone
        )

        target_date = starts_at.astimezone(
            salon_timezone
        ).date()

        # Ponovna provjera dostupnosti nakon zakljucavanja.
        available_slots = (
            self.availability_service.get_available_slots(
                tenant_id=tenant_id,
                salon_id=salon_id,
                service_id=service_id,
                employee_id=employee_id,
                start_date=target_date,
                now=now,
                # A stored offer must remain bookable if its exact interval
                # still fits, even when a cancellation changes the packing.
                exact_start=starts_at if expected_slot is not None else None,
                lock_publication=True,
            )
        )

        selected_slot = next(
            (
                slot
                for slot in available_slots
                if slot.starts_at == starts_at
            ),
            None
        )

        if selected_slot is None:

            raise SlotUnavailableError(
                "Requested appointment is no longer available"
            )

        # Ako je korisniku prethodno prikazana ponuda,
        # provjeravamo je li se u medjuvremenu promijenila.
        if expected_slot is not None:

            self._validate_expected_slot(
                expected_slot,
                selected_slot
            )

        # Savepoint omogucuje obradu greske preklapanja
        # bez ostavljanja cijele SQLAlchemy sesije u error stanju.
        try:

            with self.session.begin_nested():

                appointment = (
                    self.appointment_repository.create(
                        tenant_id=tenant_id,
                        salon_id=salon_id,
                        employee_id=employee_id,
                        service_id=service_id,
                        customer_id=customer_id,
                        starts_at=selected_slot.starts_at,
                        ends_at=selected_slot.ends_at,
                        price=selected_slot.price,
                        currency=selected_slot.currency,
                        source=source,
                        channel_id=channel_id,
                        notes=notes
                    )
                )

        except IntegrityError as exc:

            if self._is_overlap_error(exc):

                raise SlotUnavailableError(
                    "Appointment has already been booked"
                ) from exc

            raise

        except ValueError as exc:

            raise InvalidBookingError(
                str(exc)
            ) from exc

        return BookingResult.from_model(
            appointment
        )

    def cancel(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        appointment_id: UUID,
        customer_id: UUID | None = None
    ) -> BookingResult:

        appointment = (
            self.appointment_repository.get_by_id(
                tenant_id,
                salon_id,
                appointment_id
            )
        )

        if appointment is None:

            raise AppointmentNotFoundError(
                "Appointment not found"
            )

        if customer_id is not None:

            if appointment.customer_id != customer_id:

                raise AppointmentNotFoundError(
                    "Appointment not found"
                )

        # Zadrzavamo isti redoslijed zakljucavanja:
        # prvo djelatnik, zatim rezervacija.
        employee = (
            self.appointment_repository.lock_employee(
                tenant_id,
                salon_id,
                appointment.employee_id
            )
        )

        if employee is None:

            raise AppointmentNotFoundError(
                "Appointment employee not found"
            )

        # Ponovno dohvatimo aktualno stanje uz row lock.
        appointment = (
            self.appointment_repository.get_by_id(
                tenant_id,
                salon_id,
                appointment_id,
                lock=True
            )
        )

        if appointment is None:

            raise AppointmentNotFoundError(
                "Appointment not found"
            )

        if customer_id is not None:

            if appointment.customer_id != customer_id:

                raise AppointmentNotFoundError(
                    "Appointment not found"
                )

        # A concurrent admin move may have changed the employee while we
        # waited for the original employee lock. Never cancel under the wrong lock.
        if appointment.employee_id != employee.id:
            raise CancellationNotAllowedError("Appointment changed; retry")

        if appointment.status != "confirmed":

            raise CancellationNotAllowedError(
                "Appointment is not confirmed"
            )

        now = self._now()

        if appointment.starts_at <= now:

            raise CancellationNotAllowedError(
                "Appointment has already started"
            )

        cancelled = self.appointment_repository.cancel(
            tenant_id,
            salon_id,
            appointment_id,
            customer_id=customer_id,
            cancelled_at=now
        )

        if cancelled is None:

            raise CancellationNotAllowedError(
                "Appointment cannot be cancelled"
            )

        return BookingResult.from_model(
            cancelled
        )

    def get_upcoming_appointments(
        self,
        *,
        tenant_id: UUID,
        customer_id: UUID,
        salon_id: UUID | None = None
    ) -> list[BookingResult]:

        customer = self.customer_repository.get_by_id(
            tenant_id,
            customer_id
        )

        if customer is None:

            return []

        appointments = (
            self.appointment_repository.list_by_customer(
                tenant_id=tenant_id,
                customer_id=customer_id,
                salon_id=salon_id,
                from_at=self._now(),
                status="confirmed"
            )
        )

        return [
            BookingResult.from_model(appointment)
            for appointment in appointments
        ]