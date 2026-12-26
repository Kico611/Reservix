from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    String,
    DateTime,
    ForeignKey,
    CheckConstraint,
    Uuid,
    func,
)

from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class ProcessedWebhookMessage(Base):

    __tablename__ = "processed_webhook_messages"

    __table_args__ = (
        CheckConstraint("disposition IN ('processed', 'stale', 'future_timestamp', 'out_of_order', 'invalid_timestamp', 'rate_limited')",
                        name="valid_disposition"),
        CheckConstraint(
            "length(trim(provider_message_id)) > 0",
            name="provider_message_id_not_empty"
        ),
    )

    channel_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "whatsapp_channels.id",
            ondelete="RESTRICT"
        ),
        primary_key=True
    )

    provider_message_id: Mapped[str] = mapped_column(
        String(255),
        primary_key=True
    )

    disposition: Mapped[str] = mapped_column(String(30), nullable=False, server_default="processed")

    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.clock_timestamp(),
        index=True
    )