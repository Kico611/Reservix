from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    String,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    CheckConstraint,
    Index,
    Uuid,
    func,
    true,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class Membership(Base):
    __tablename__ = "memberships"

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "salon_id"],
            ["salons.tenant_id", "salons.id"],
            name="fk_memberships_salon",
            ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["salon_id", "employee_id"],
            ["employees.salon_id", "employees.id"],
            name="fk_memberships_employee",
            ondelete="RESTRICT"
        ),
        CheckConstraint(
            "role IN ('owner', 'admin', 'employee')",
            name="valid_membership_role"
        ),
        CheckConstraint(
            """
            (
                role = 'owner'
                AND salon_id IS NULL
                AND employee_id IS NULL
            )
            OR
            (
                role = 'admin'
                AND salon_id IS NOT NULL
                AND employee_id IS NULL
            )
            OR
            (
                role = 'employee'
                AND salon_id IS NOT NULL
                AND employee_id IS NOT NULL
            )
            """,
            name="valid_membership_scope"
        ),
        Index(
            "uq_memberships_tenant_scope",
            "user_id",
            "tenant_id",
            unique=True,
            postgresql_where=text(
                "salon_id IS NULL"
            )
        ),
        Index(
            "uq_memberships_salon_scope",
            "user_id",
            "tenant_id",
            "salon_id",
            unique=True,
            postgresql_where=text(
                "salon_id IS NOT NULL"
            )
        ),
        Index(
            "ix_memberships_user_id",
            "user_id"
        ),
        Index(
            "ix_memberships_tenant_id",
            "tenant_id"
        ),
        Index(
            "ix_memberships_salon_id",
            "salon_id"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False
    )

    tenant_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("tenants.id", ondelete="RESTRICT"),
        nullable=False
    )

    salon_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        nullable=True
    )

    employee_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        nullable=True
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False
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