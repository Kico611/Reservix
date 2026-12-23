from datetime import time, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    SmallInteger,
    Time,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class WorkingHours(Base):
    __tablename__ = "working_hours"

    __table_args__ = (
        CheckConstraint(
            "day_of_week BETWEEN 0 AND 6",
            name="valid_day_of_week"
        ),
        CheckConstraint(
            "start_time < end_time",
            name="valid_working_hours"
        ),
        UniqueConstraint(
            "employee_id",
            "day_of_week",
            "start_time",
            name="uq_working_hours_employee_day_start"
        ),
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

    day_of_week: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False
    )

    start_time: Mapped[time] = mapped_column(
        Time,
        nullable=False
    )

    end_time: Mapped[time] = mapped_column(
        Time,
        nullable=False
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