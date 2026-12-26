"""Durable, channel-scoped circuit breaker. No secrets or message content."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class ChannelCircuit(Base):
    __tablename__ = "channel_circuits"

    channel_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("whatsapp_channels.id", ondelete="CASCADE"), primary_key=True)
    # NULL means manual hold. No row means closed; past timestamp means expired.
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(100), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp())
