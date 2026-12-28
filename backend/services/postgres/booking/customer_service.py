import hashlib
import json
import re

from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from models import Customer

from repositories.postgres import (
    CustomerRepository,
    ChannelRepository,
)

from services.postgres.booking.availability_service import (
    AvailableSlot,
)

from services.postgres.booking.booking_service import (
    BookingService,
    BookingResult,
    utc_now,
)

from services.postgres.booking.exceptions import (
    InvalidBookingError,
    AppointmentNotFoundError,
    CustomerNameRequiredError,
    InvalidCustomerIdentityError,
    CustomerIdentityConflictError,
    CustomerChannelUnavailableError,
)


@dataclass(frozen=True)
class CustomerProfile:

    id: UUID
    tenant_id: UUID
    full_name: str | None
    phone_number: str | None

    @property
    def requires_name(self) -> bool:
        return not self.full_name

    @classmethod
    def from_model(
        cls,
        customer: Customer
    ) -> "CustomerProfile":

        return cls(
            id=customer.id,
            tenant_id=customer.tenant_id,
            full_name=customer.full_name,
            phone_number=customer.phone_number
        )


class CustomerService:

    IDENTIFIER_TYPES = {
        "phone",
        "lid",
        "bsuid"
    }

    def __init__(
        self,
        session: Session,
        clock: Callable[[], datetime] = utc_now
    ):

        self.session = session

        self.customer_repository = CustomerRepository(
            session
        )

        self.channel_repository = ChannelRepository(
            session
        )

        self.booking_service = BookingService(
            session,
            clock=clock
        )

    @classmethod
    def _normalize_identity(
        cls,
        sender_type: str,
        sender: str
    ) -> tuple[str, str]:

        sender_type = sender_type.strip().lower()
        sender = sender.strip()

        if sender_type not in cls.IDENTIFIER_TYPES:

            raise InvalidCustomerIdentityError(
                "Invalid sender type"
            )

        if not sender or len(sender) > 255:

            raise InvalidCustomerIdentityError(
                "Invalid sender identifier"
            )

        if sender_type == "phone":

            if not re.fullmatch(
                r"\+[1-9][0-9]{1,14}",
                sender
            ):

                raise InvalidCustomerIdentityError(
                    "Invalid phone number"
                )

        return sender_type, sender

    @staticmethod
    def _validate_name(
        full_name: str | None
    ) -> str:

        if full_name is None:

            raise CustomerNameRequiredError(
                "Customer name is required"
            )

        full_name = " ".join(full_name.split())

        if not full_name or len(full_name) > 150:

            raise CustomerNameRequiredError(
                "Invalid customer name"
            )

        return full_name

    def _validate_channel(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        channel_id: UUID
    ):

        salons = (
            self.channel_repository.get_active_salons(
                channel_id
            )
        )

        if not any(
            salon.id == salon_id
            and salon.tenant_id == tenant_id
            for salon in salons
        ):

            raise CustomerChannelUnavailableError(
                "Channel is not available for this salon"
            )

    def _lock_identity(
        self,
        tenant_id: UUID,
        channel_id: UUID,
        sender_type: str,
        sender: str
    ):

        # Telefonski broj je jedinstven unutar tenanta,
        # pa ga zakljucavamo neovisno o kanalu.
        if sender_type == "phone":

            parts = [
                "reservix-customer",
                str(tenant_id),
                sender_type,
                sender
            ]

        else:

            parts = [
                "reservix-customer",
                str(tenant_id),
                str(channel_id),
                sender_type,
                sender
            ]

        payload = json.dumps(
            parts,
            separators=(",", ":")
        ).encode("utf-8")

        digest = hashlib.blake2b(
            payload,
            digest_size=8
        ).digest()

        lock_key = int.from_bytes(
            digest,
            byteorder="big",
            signed=True
        )

        self.session.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "CAST(:lock_key AS bigint))"
            ),
            {"lock_key": lock_key}
        )

    def find_customer(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        channel_id: UUID,
        sender_type: str,
        sender: str
    ) -> CustomerProfile | None:

        sender_type, sender = self._normalize_identity(
            sender_type,
            sender
        )

        self._validate_channel(
            tenant_id,
            salon_id,
            channel_id
        )

        customer = (
            self.customer_repository.get_by_identity(
                tenant_id=tenant_id,
                channel_id=channel_id,
                identifier_type=sender_type,
                identifier_value=sender
            )
        )

        if customer is None:
            return None

        return CustomerProfile.from_model(
            customer
        )

    def _resolve_customer_for_booking(
        self,
        *,
        tenant_id: UUID,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        full_name: str | None,
        username: str | None
    ) -> Customer:

        customer = (
            self.customer_repository.get_by_identity(
                tenant_id=tenant_id,
                channel_id=channel_id,
                identifier_type=sender_type,
                identifier_value=sender
            )
        )

        if customer is not None:

            # Postojece ime ne prepisujemo
            # pri svakoj novoj rezervaciji.
            if not customer.full_name:

                name = self._validate_name(
                    full_name
                )

                customer = (
                    self.customer_repository.update_name(
                        tenant_id,
                        customer.id,
                        name
                    )
                )

        else:

            name = self._validate_name(
                full_name
            )

            phone_number = None

            if sender_type == "phone":

                phone_number = sender

                existing = (
                    self.customer_repository.get_by_phone(
                        tenant_id,
                        phone_number
                    )
                )

                if existing is not None:

                    # Ne povezujemo automatski profile
                    # koji nemaju potvrden identitet.
                    raise CustomerIdentityConflictError(
                        "Phone already belongs to an existing profile"
                    )

            customer = self.customer_repository.create(
                tenant_id=tenant_id,
                full_name=name,
                phone_number=phone_number
            )

        try:

            self.customer_repository.link_identity(
                tenant_id=tenant_id,
                customer_id=customer.id,
                channel_id=channel_id,
                identifier_type=sender_type,
                identifier_value=sender,
                username=username
            )

        except ValueError as exc:

            raise CustomerIdentityConflictError(
                "Customer identity could not be linked"
            ) from exc

        return customer

    def book_for_sender(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        expected_slot: AvailableSlot,
        full_name: str | None = None,
        username: str | None = None
    ) -> BookingResult:

        sender_type, sender = self._normalize_identity(
            sender_type,
            sender
        )

        if (
            expected_slot.tenant_id != tenant_id
            or expected_slot.salon_id != salon_id
        ):

            raise InvalidBookingError(
                "Selected slot belongs to another salon"
            )

        if username is not None:

            username = username.strip()

            if not username or len(username) > 100:

                raise InvalidCustomerIdentityError(
                    "Invalid username"
                )

        self._validate_channel(
            tenant_id,
            salon_id,
            channel_id
        )

        self._lock_identity(
            tenant_id,
            channel_id,
            sender_type,
            sender
        )

        # Ponovna provjera nakon zakljucavanja.
        self._validate_channel(
            tenant_id,
            salon_id,
            channel_id
        )

        # Ako rezerviranje ne uspije, ponistavamo
        # i eventualno kreiranje novog klijenta.
        with self.session.begin_nested():

            customer = (
                self._resolve_customer_for_booking(
                    tenant_id=tenant_id,
                    channel_id=channel_id,
                    sender_type=sender_type,
                    sender=sender,
                    full_name=full_name,
                    username=username
                )
            )

            result = self.booking_service.book(
                tenant_id=tenant_id,
                salon_id=salon_id,
                employee_id=expected_slot.employee_id,
                service_id=expected_slot.service_id,
                customer_id=customer.id,
                starts_at=expected_slot.starts_at,
                source="whatsapp",
                channel_id=channel_id,
                expected_slot=expected_slot
            )

        return result

    def get_upcoming_appointments(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        channel_id: UUID,
        sender_type: str,
        sender: str
    ) -> list[BookingResult]:

        customer = self.find_customer(
            tenant_id=tenant_id,
            salon_id=salon_id,
            channel_id=channel_id,
            sender_type=sender_type,
            sender=sender
        )

        if customer is None:
            return []

        return (
            self.booking_service.get_upcoming_appointments(
                tenant_id=tenant_id,
                customer_id=customer.id,
                salon_id=salon_id
            )
        )

    def cancel_for_sender(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        appointment_id: UUID
    ) -> BookingResult:

        customer = self.find_customer(
            tenant_id=tenant_id,
            salon_id=salon_id,
            channel_id=channel_id,
            sender_type=sender_type,
            sender=sender
        )

        if customer is None:

            raise AppointmentNotFoundError(
                "Appointment not found"
            )

        return self.booking_service.cancel(
            tenant_id=tenant_id,
            salon_id=salon_id,
            appointment_id=appointment_id,
            customer_id=customer.id
        )