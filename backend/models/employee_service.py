from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Integer,
    Numeric,
    Boolean,
    DateTime,
    ForeignKeyConstraint,
    CheckConstraint,
    Index,
    Uuid,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class EmployeeService(Base):
    __tablename__ = "employee_services"

    __table_args__ = (
        ForeignKeyConstraint(
            ["salon_id", "employee_id"],
            ["employees.salon_id", "employees.id"],
            name="fk_employee_services_employee",
            ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["salon_id", "service_id"],
            ["services.salon_id", "services.id"],
            name="fk_employee_services_service",
            ondelete="RESTRICT"
        ),
        CheckConstraint(
            "custom_duration_minutes > 0",
            name="positive_custom_duration"
        ),
        CheckConstraint(
            "custom_price >= 0",
            name="non_negative_custom_price"
        ),
        Index(
            "ix_employee_services_salon_employee",
            "salon_id",
            "employee_id"
        ),
        Index(
            "ix_employee_services_salon_service",
            "salon_id",
            "service_id"
        ),
    )

    employee_id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True
    )

    service_id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True
    )

    salon_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False
    )

    custom_duration_minutes: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    custom_price: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 2),
        nullable=True
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=true()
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