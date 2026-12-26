"""Bounded, deduplicated delivery evidence, even before an outbox ID is known."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class DeliveryReceipt(Base):
    __tablename__ = "delivery_receipts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('accepted', 'sent', 'delivered', 'read', 'failed')",
            name="valid_status",
        ),
        CheckConstraint("length(btrim(provider_message_id)) > 0", name="message_id_not_empty"),
        Index("ix_delivery_receipts_observed_at", "observed_at"),
    )

    channel_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("whatsapp_channels.id", ondelete="RESTRICT"), primary_key=True,
    )
    provider_message_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), primary_key=True)
    # Provider time, when supplied. Do not substitute local time for missing data.
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # First observed occurrence of this status (duplicates do not overwrite it).
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp(),
    )
