"""Single-use credential setup and security audit records."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base


class PasswordSetup(Base):
    __tablename__ = 'password_setups'
    __table_args__ = (
        CheckConstraint('expires_at > created_at', name='valid_expiry'),
        Index('ix_password_setups_expires_at', 'expires_at'),
    )
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuthAccountEvent(Base):
    __tablename__ = 'auth_account_events'
    __table_args__ = (
        CheckConstraint("action IN ('account_created','reset_issued','password_set','password_changed','sessions_revoked')", name='valid_action'),
        Index('ix_auth_account_events_target_created', 'target_id', 'created_at'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    actor_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    target_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('users.id', ondelete='RESTRICT'), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
