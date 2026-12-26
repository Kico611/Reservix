"""Persist lookup reservations separately from send attempts."""
from datetime import datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class DeliveryReconciliationJob(Base):
    __tablename__ = 'delivery_reconciliation_jobs'
    __table_args__ = (
        CheckConstraint('attempts BETWEEN 1 AND 3', name='valid_attempts'),
        Index('ix_delivery_reconciliation_jobs_last_attempt', 'last_attempt_at'),
        Index('ix_delivery_reconciliation_jobs_pause', 'pause_until'),
    )
    outbox_id: Mapped[int] = mapped_column(BigInteger, ForeignKey('outbound_messages.id', ondelete='CASCADE'), primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False)
    last_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    next_check_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    pause_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(100))
