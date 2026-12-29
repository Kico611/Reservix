from datetime import datetime, time
from datetime import date as DateValue
from uuid import UUID, uuid4

from sqlalchemy import (
    Date,
    Time,
    Boolean,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    String,
    Uuid,
    func,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from sqlalchemy.dialects.postgresql import JSONB
from core.database import Base


class ScheduleOverride(Base):
    __tablename__ = "schedule_overrides"

    __table_args__ = (
        UniqueConstraint(
            "employee_id",
            "date",
            name="uq_schedule_overrides_employee_date"
        ),
        CheckConstraint(
            """
            (
                is_day_off = true
                AND start_time IS NULL
                AND end_time IS NULL
            )
            OR
            (
                is_day_off = false
                AND start_time IS NOT NULL
                AND end_time IS NOT NULL
                AND start_time < end_time
            )
            """,
            name="valid_schedule_override"
        ),
        CheckConstraint("extra_intervals IS NULL OR (NOT is_day_off AND jsonb_typeof(extra_intervals) = 'array')", name="extra_intervals"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4
    )

    employee_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False
    )

    date: Mapped[DateValue] = mapped_column(
        Date,
        nullable=False
    )

    start_time: Mapped[time | None] = mapped_column(
        Time,
        nullable=True
    )

    end_time: Mapped[time | None] = mapped_column(
        Time,
        nullable=True
    )

    is_day_off: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false()
    )

    extra_intervals: Mapped[list | None] = mapped_column(JSONB(none_as_null=True), nullable=True)

    reason: Mapped[str | None] = mapped_column(
        String(255),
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