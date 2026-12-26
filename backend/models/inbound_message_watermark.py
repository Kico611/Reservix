"""Ordering boundary independent of conversation expiration or reset."""
from datetime import datetime
from uuid import UUID
from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class InboundMessageWatermark(Base):
    __tablename__ = "inbound_message_watermarks"
    channel_id: Mapped[UUID] = mapped_column(Uuid,
        ForeignKey("whatsapp_channels.id", ondelete="CASCADE"), primary_key=True)
    sender_type: Mapped[str] = mapped_column(String(20), primary_key=True)
    sender_value: Mapped[str] = mapped_column(String(255), primary_key=True)
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
