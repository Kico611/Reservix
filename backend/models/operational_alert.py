"""Durable alert history, separate from provider health and delivery state."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class OperationalAlert(Base):
    __tablename__ = 'operational_alerts'
    __table_args__ = (
        CheckConstraint("severity IN ('warning','critical')", name='valid_severity'),
        CheckConstraint("metric >= 0 AND observation_count >= 1", name='valid_counts'),
        CheckConstraint("last_seen_at >= opened_at AND (resolved_at IS NULL OR resolved_at >= last_seen_at)", name='valid_times'),
        CheckConstraint("(channel_id IS NULL AND scope = 'database') OR (channel_id IS NOT NULL AND scope = CAST(channel_id AS text))", name='valid_scope'),
        Index('uq_operational_alerts_open', 'scope', 'code', unique=True, postgresql_where=text('resolved_at IS NULL')),
        Index('ix_operational_alerts_channel_id', 'channel_id'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    scope: Mapped[str] = mapped_column(String(36), nullable=False)
    channel_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey('whatsapp_channels.id', ondelete='CASCADE'))
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(8), nullable=False)
    intervention_required: Mapped[bool] = mapped_column(Boolean, nullable=False)
    metric: Mapped[int] = mapped_column(BigInteger, nullable=False)
    observation_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OperationalMonitorState(Base):
    __tablename__ = 'operational_monitor_state'
    __table_args__ = (CheckConstraint('id = 1', name='singleton'), CheckConstraint('run_count >= 0', name='valid_count'))
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_count: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text('0'))
