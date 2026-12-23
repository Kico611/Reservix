from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    String,
    DateTime,
    UniqueConstraint,
    CheckConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class WhatsAppChannel(Base):
    __tablename__ = "whatsapp_channels"

    __table_args__ = (
        UniqueConstraint(
            "provider",
            "provider_channel_id",
            name="uq_whatsapp_channels_provider_id"
        ),
        UniqueConstraint(
            "id",
            "channel_type",
            name="uq_whatsapp_channels_id_type"
        ),
        CheckConstraint(
            "channel_type IN ('shared', 'dedicated')",
            name="valid_channel_type"
        ),
        CheckConstraint(
            "status IN ('active', 'inactive', 'suspended')",
            name="valid_channel_status"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False
    )

    provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    provider_channel_id: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    phone_number: Mapped[str] = mapped_column(
        String(30),
        nullable=False
    )

    credential_ref: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    channel_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="inactive"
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