"""Durable singleton checkpoint for database maintenance."""
from datetime import datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, Integer, func, text
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class DatabaseMaintenanceState(Base):
    __tablename__ = "database_maintenance_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint("auth_sessions_deleted >= 0 AND password_setups_deleted >= 0", name="nonnegative_auth_counts"),
        CheckConstraint("run_count >= 0 AND sessions_deleted >= 0 AND buckets_deleted >= 0 AND messages_expired >= 0", name="nonnegative_counts"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp())
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_count: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    sessions_deleted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    buckets_deleted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    messages_expired: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    auth_sessions_deleted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    password_setups_deleted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
