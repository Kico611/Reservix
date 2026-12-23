from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class Customer(Base):
    __tablename__ = "customers"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "id",
            name="uq_customers_tenant_id_id"
        ),
        UniqueConstraint(
            "tenant_id",
            "phone_number",
            name="uq_customers_tenant_phone"
        ),
        CheckConstraint(
            "full_name IS NULL OR length(trim(full_name)) > 0",
            name="valid_full_name"
        ),
        CheckConstraint(
            """
            phone_number IS NULL
            OR phone_number ~ '^[+][1-9][0-9]{1,14}$'
            """,
            name="valid_phone_number"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4
    )

    tenant_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    full_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True
    )

    phone_number: Mapped[str | None] = mapped_column(
        String(30),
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