from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import (
    Appointment,
    Employee,
    Salon,
    SalonChannel,
    WhatsAppChannel,
    Customer,
)

from repositories.postgres.service_repository import (
    ServiceRepository
)


class AppointmentRepository:

    STATUSES = {
        "confirmed",
        "completed",
        "cancelled",
        "no_show"
    }

    SOURCES = {
        "whatsapp",
        "admin",
        "import"
    }

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _to_utc(value: datetime) -> datetime:

        if value.utcoffset() is None:
            raise ValueError(
                "Timezone-aware datetime is required"
            )

        return value.astimezone(timezone.utc)

    @classmethod
    def _validate_interval(
        cls,
        starts_at: datetime,
        ends_at: datetime
    ) -> tuple[datetime, datetime]:

        starts_at = cls._to_utc(starts_at)
        ends_at = cls._to_utc(ends_at)

        if starts_at >= ends_at:
            raise ValueError("Invalid appointment interval")

        return starts_at, ends_at

    def _scoped_query(
        self,
        tenant_id: UUID,
        salon_id: UUID
    ):
        return select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.salon_id == salon_id
        )

    def lock_employee(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID
    ) -> Employee | None:

        stmt = (
            select(Employee)
            .join(
                Salon,
                Salon.id == Employee.salon_id
            )
            .where(
                Salon.tenant_id == tenant_id,
                Employee.salon_id == salon_id,
                Employee.id == employee_id
            )
            .with_for_update(of=Employee)
            .execution_options(populate_existing=True)
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def get_by_id(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        appointment_id: UUID,
        lock: bool = False
    ) -> Appointment | None:

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        ).where(
            Appointment.id == appointment_id
        )

        if lock:
            stmt = (
                stmt.with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def create(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        service_id: UUID,
        customer_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        currency: str,
        source: str,
        price: Decimal | None = None,
        channel_id: UUID | None = None,
        notes: str | None = None
    ) -> Appointment:

        starts_at, ends_at = self._validate_interval(
            starts_at,
            ends_at
        )

        if source not in self.SOURCES:
            raise ValueError("Invalid appointment source")

        if source == "whatsapp" and channel_id is None:
            raise ValueError(
                "WhatsApp channel is required"
            )

        if price is not None:
            if not price.is_finite() or price < 0:
                raise ValueError("Invalid price")

        employee = self.lock_employee(
            tenant_id,
            salon_id,
            employee_id
        )

        if employee is None or not employee.is_active:
            raise ValueError(
                "Employee is not available"
            )

        service_repo = ServiceRepository(
            self.session
        )

        options = service_repo.list_employees_for_service(
            tenant_id,
            salon_id,
            service_id
        )

        if not any(
            option.employee_id == employee_id
            for option in options
        ):
            raise ValueError(
                "Employee cannot perform this service"
            )

        customer = self.session.scalars(
            select(Customer).where(
                Customer.tenant_id == tenant_id,
                Customer.id == customer_id
            )
        ).one_or_none()

        if customer is None:
            raise ValueError("Customer not found")

        if channel_id is not None:

            stmt = (
                select(SalonChannel.channel_id)
                .join(
                    WhatsAppChannel,
                    WhatsAppChannel.id
                    == SalonChannel.channel_id
                )
                .where(
                    SalonChannel.channel_id == channel_id,
                    SalonChannel.salon_id == salon_id,
                    SalonChannel.is_active.is_(True),
                    WhatsAppChannel.status == "active"
                )
            )

            channel_exists = self.session.scalar(
                select(stmt.exists())
            )

            if not channel_exists:
                raise ValueError(
                    "Channel is not active for this salon"
                )

        appointment = Appointment(
            tenant_id=tenant_id,
            salon_id=salon_id,
            employee_id=employee_id,
            service_id=service_id,
            customer_id=customer_id,
            channel_id=channel_id,
            starts_at=starts_at,
            ends_at=ends_at,
            price=price,
            currency=currency,
            source=source,
            status="confirmed",
            notes=notes
        )

        self.session.add(appointment)
        self.session.flush()

        return appointment

    def list_by_salon(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        status: str | None = None
    ) -> list[Appointment]:

        starts_at, ends_at = self._validate_interval(
            starts_at,
            ends_at
        )

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        ).where(
            Appointment.starts_at < ends_at,
            Appointment.ends_at > starts_at
        )

        if status is not None:

            if status not in self.STATUSES:
                raise ValueError("Invalid status")

            stmt = stmt.where(
                Appointment.status == status
            )

        stmt = stmt.order_by(
            Appointment.starts_at,
            Appointment.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def list_by_employee(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        status: str | None = None
    ) -> list[Appointment]:

        starts_at, ends_at = self._validate_interval(
            starts_at,
            ends_at
        )

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        ).where(
            Appointment.employee_id == employee_id,
            Appointment.starts_at < ends_at,
            Appointment.ends_at > starts_at
        )

        if status is not None:

            if status not in self.STATUSES:
                raise ValueError("Invalid status")

            stmt = stmt.where(
                Appointment.status == status
            )

        stmt = stmt.order_by(
            Appointment.starts_at,
            Appointment.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def list_busy_intervals(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        starts_at: datetime,
        ends_at: datetime
    ) -> list[tuple[datetime, datetime]]:

        starts_at, ends_at = self._validate_interval(
            starts_at,
            ends_at
        )

        stmt = (
            select(
                Appointment.starts_at,
                Appointment.ends_at
            )
            .where(
                Appointment.tenant_id == tenant_id,
                Appointment.salon_id == salon_id,
                Appointment.employee_id == employee_id,
                Appointment.status == "confirmed",
                Appointment.starts_at < ends_at,
                Appointment.ends_at > starts_at
            )
            .order_by(
                Appointment.starts_at
            )
        )

        return [
            (start, end)
            for start, end
            in self.session.execute(stmt).all()
        ]

    def list_by_customer(
        self,
        tenant_id: UUID,
        customer_id: UUID,
        salon_id: UUID | None = None,
        from_at: datetime | None = None,
        status: str | None = None
    ) -> list[Appointment]:

        stmt = select(Appointment).where(
            Appointment.tenant_id == tenant_id,
            Appointment.customer_id == customer_id
        )

        if salon_id is not None:
            stmt = stmt.where(
                Appointment.salon_id == salon_id
            )

        if from_at is not None:
            stmt = stmt.where(
                Appointment.starts_at
                >= self._to_utc(from_at)
            )

        if status is not None:

            if status not in self.STATUSES:
                raise ValueError("Invalid status")

            stmt = stmt.where(
                Appointment.status == status
            )

        stmt = stmt.order_by(
            Appointment.starts_at,
            Appointment.id
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def cancel(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        appointment_id: UUID,
        *,
        customer_id: UUID | None = None,
        cancelled_at: datetime | None = None
    ) -> Appointment | None:

        stmt = self._scoped_query(
            tenant_id,
            salon_id
        ).where(
            Appointment.id == appointment_id
        )

        if customer_id is not None:
            stmt = stmt.where(
                Appointment.customer_id == customer_id
            )

        stmt = (
            stmt.with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        appointment = self.session.scalars(
            stmt
        ).one_or_none()

        if appointment is None:
            return None

        if appointment.status != "confirmed":
            return None

        cancellation_time = (
        self._to_utc(cancelled_at)
        if cancelled_at is not None
        else datetime.now(timezone.utc)
        )

        appointment.status = "cancelled"
        appointment.cancelled_at = cancellation_time

        self.session.flush()

        return appointment