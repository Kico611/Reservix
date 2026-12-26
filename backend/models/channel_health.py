"""Latest durable provider observation; independent of administrative state."""
from datetime import datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class ChannelHealthState(Base):
    __tablename__ = "channel_health_states"
    __table_args__ = (
        CheckConstraint("status IN ('AUTH','INIT','LAUNCH','QR','STOP','SYNC_ERROR','UNKNOWN')", name="valid_status"),
        CheckConstraint("consecutive_failures >= 0", name="valid_failures"),
        CheckConstraint("http_status IS NULL OR http_status BETWEEN 100 AND 599", name="valid_http_status"),
    )
    channel_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("whatsapp_channels.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    last_error_code: Mapped[str | None] = mapped_column(String(100))
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unhealthy_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False)
