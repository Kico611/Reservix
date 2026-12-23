from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    String,
    DateTime,
    Uuid,
    ForeignKeyConstraint,
    CheckConstraint,
    Index,
    func,
)

from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class CustomerSalonPreference(Base):

    __tablename__ = "customer_salon_preferences"

    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "salon_id"],
            [
                "salon_channels.channel_id",
                "salon_channels.salon_id"
            ],
            ondelete="RESTRICT"
        ),

        CheckConstraint(
            "sender_type IN ('phone', 'lid', 'bsuid')",
            name="valid_sender_type"
        ),

        CheckConstraint(
            "length(trim(sender)) > 0",
            name="sender_not_empty"
        ),

        Index(
            "ix_customer_salon_preferences_channel_salon",
            "channel_id",
            "salon_id"
        ),
    )

    channel_id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True
    )

    sender_type: Mapped[str] = mapped_column(
        String(20),
        primary_key=True
    )

    sender: Mapped[str] = mapped_column(
        String(255),
        primary_key=True
    )

    salon_id: Mapped[UUID] = mapped_column(
        Uuid,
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
        onupdate=func.now(),
        index=True
    )