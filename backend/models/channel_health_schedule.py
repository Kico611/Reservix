from datetime import datetime
from uuid import UUID
from sqlalchemy import DateTime, ForeignKey, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class ChannelHealthSchedule(Base):
    __tablename__ = "channel_health_schedules"
    channel_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("whatsapp_channels.id", ondelete="CASCADE"), primary_key=True)
    next_check_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    claim_token: Mapped[UUID | None] = mapped_column(Uuid)
