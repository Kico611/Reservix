"""Durable health-owned holds, separate from operator/sender circuit holds."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class ChannelHealthIncident(Base):
    __tablename__ = "channel_health_incidents"
    __table_args__ = (
        CheckConstraint("success_streak BETWEEN 0 AND 2", name="valid_streak"),
        CheckConstraint("closed_at IS NULL OR closed_at >= opened_at", name="valid_interval"),
        Index("uq_channel_health_incidents_open", "channel_id", unique=True,
              postgresql_where=text("closed_at IS NULL")),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    channel_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("whatsapp_channels.id", ondelete="CASCADE"), nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    initial_reason: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(String(100), nullable=False)
    intervention_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    success_streak: Mapped[int] = mapped_column(Integer, nullable=False)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
