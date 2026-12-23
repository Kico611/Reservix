from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    String,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    CheckConstraint,
    Index,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class CustomerIdentity(Base):
    __tablename__ = "customer_identities"

    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_customer_identities_customer",
            ondelete="CASCADE"
        ),
        UniqueConstraint(
            "tenant_id",
            "channel_id",
            "identifier_type",
            "identifier_value",
            name="uq_customer_identities_identifier"
        ),
        CheckConstraint(
            "identifier_type IN ('phone', 'lid', 'bsuid')",
            name="valid_identifier_type"
        ),
        CheckConstraint(
            "length(trim(identifier_value)) > 0",
            name="valid_identifier_value"
        ),
        Index(
            "ix_customer_identities_customer",
            "tenant_id",
            "customer_id"
        ),
        Index(
            "ix_customer_identities_channel_id",
            "channel_id"
        ),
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

    customer_id: Mapped[UUID] = mapped_column(
        Uuid,
        nullable=False
    )

    channel_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "whatsapp_channels.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    identifier_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    identifier_value: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    username: Mapped[str | None] = mapped_column(
        String(100),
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