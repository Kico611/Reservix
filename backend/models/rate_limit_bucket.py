from uuid import UUID
from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base

class RateLimitBucket(Base):
    __tablename__ = "rate_limit_buckets"
    __table_args__ = (
        CheckConstraint("scope IN ('inbound_channel', 'inbound_sender', 'outbound_channel', 'outbound_provider', 'auth_login_global', 'auth_login_email')", name="valid_scope"),
        CheckConstraint("(scope IN ('outbound_provider', 'auth_login_global', 'auth_login_email') AND channel_id IS NULL) OR (scope NOT IN ('outbound_provider', 'auth_login_global', 'auth_login_email') AND channel_id IS NOT NULL)", name="valid_channel"),
        CheckConstraint("used >= 0", name="nonnegative_used"),
        Index("ix_rate_limit_buckets_channel_id", "channel_id"),
        Index("ix_rate_limit_buckets_window_start", "window_start"),
    )
    scope: Mapped[str] = mapped_column(String(24), primary_key=True)
    subject: Mapped[str] = mapped_column(String(110), primary_key=True)
    channel_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("whatsapp_channels.id", ondelete="CASCADE"))
    window_start: Mapped[int] = mapped_column(BigInteger, nullable=False)
    used: Mapped[int] = mapped_column(Integer, nullable=False)
