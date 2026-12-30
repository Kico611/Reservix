from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    String,
    Text,
    Numeric,
    DateTime,
    ForeignKeyConstraint,
    CheckConstraint,
    Index,
    Uuid,
    column,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class Appointment(Base):
    __tablename__ = "appointments"

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "salon_id"],
            ["salons.tenant_id", "salons.id"],
            name="fk_appointments_salon",
            ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["salon_id", "employee_id"],
            ["employees.salon_id", "employees.id"],
            name="fk_appointments_employee",
            ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["salon_id", "service_id"],
            ["services.salon_id", "services.id"],
            name="fk_appointments_service",
            ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["employee_id", "service_id"],
            [
                "employee_services.employee_id",
                "employee_services.service_id"
            ],
            name="fk_appointments_employee_service",
            ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_appointments_customer",
            ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["channel_id", "salon_id"],
            [
                "salon_channels.channel_id",
                "salon_channels.salon_id"
            ],
            name="fk_appointments_salon_channel",
            ondelete="RESTRICT"
        ),
        CheckConstraint(
            "starts_at < ends_at",
            name="valid_appointment_interval"
        ),
        CheckConstraint(
            "price >= 0",
            name="non_negative_price"
        ),
        CheckConstraint(
            """
            status IN (
                'confirmed',
                'completed',
                'cancelled',
                'no_show'
            )
            """,
            name="valid_appointment_status"
        ),
        CheckConstraint(
            "source IN ('whatsapp', 'admin', 'import')",
            name="valid_appointment_source"
        ),
        CheckConstraint(
            "source != 'whatsapp' OR channel_id IS NOT NULL",
            name="whatsapp_channel_required"
        ),
        CheckConstraint(
            """
            (status = 'cancelled' AND cancelled_at IS NOT NULL)
            OR
            (status != 'cancelled' AND cancelled_at IS NULL)
            """,
            name="valid_cancellation"
        ),
        ExcludeConstraint(
            ("employee_id", "="),
            (
                func.tstzrange(
                    column("starts_at"),
                    column("ends_at"),
                    "[)"
                ),
                "&&"
            ),
            where=text("status = 'confirmed'"),
            using="gist",
            name="ex_appointments_employee_overlap"
        ),
        Index(
            "ix_appointments_salon_starts_at",
            "salon_id",
            "starts_at"
        ),
        Index(
            "ix_appointments_employee_starts_at",
            "employee_id",
            "starts_at"
        ),
        Index(
            "ix_appointments_customer_starts_at",
            "customer_id",
            "starts_at"
        ),
        Index("ix_appointments_confirmed_end", "ends_at", "id",
              postgresql_where=text("status = 'confirmed'")),
        Index("ix_appointments_channel_reminder", "channel_id", "starts_at", "id",
              postgresql_where=text("status = 'confirmed' AND source = 'whatsapp'")),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4
    )

    tenant_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False
    )

    salon_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False
    )

    employee_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False
    )

    service_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False
    )

    customer_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False
    )

    channel_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        nullable=True
    )

    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    ends_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    price: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        nullable=True
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="confirmed"
    )

    source: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )