from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    String,
    Text,
    DateTime,
    ForeignKey,
    CheckConstraint,
    Index,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class TimeBlock(Base):
    __tablename__ = "time_blocks"

    __table_args__ = (
        CheckConstraint(
            "starts_at < ends_at",
            name="valid_time_block"
        ),
        CheckConstraint(
            """
            block_type IN (
                'break',
                'vacation',
                'sick_leave',
                'personal',
                'other'
            )
            """,
            name="valid_block_type"
        ),
        Index(
            "ix_time_blocks_employee_starts_at",
            "employee_id",
            "starts_at"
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

    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    ends_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    block_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False
    )

    reason: Mapped[str | None] = mapped_column(
        Text,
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