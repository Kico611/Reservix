from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    String,
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Uuid,
    func,
    true,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class SalonChannel(Base):
    __tablename__ = "salon_channels"

    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "channel_type"],
            [
                "whatsapp_channels.id",
                "whatsapp_channels.channel_type"
            ],
            name="fk_salon_channels_channel_type",
            ondelete="RESTRICT"
        ),
        Index(
            "ix_salon_channels_salon_id",
            "salon_id"
        ),
        Index(
            "uq_salon_channels_active_dedicated",
            "channel_id",
            unique=True,
            postgresql_where=text(
                "channel_type = 'dedicated' AND is_active = true"
            )
        ),
    )

    channel_id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True
    )

    salon_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("salons.id", ondelete="RESTRICT"),
        primary_key=True
    )

    channel_type: Mapped[str] = mapped_column(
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