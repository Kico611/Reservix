from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Identity,
    Index, Integer, String, UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class OutboundMessage(Base):
    __tablename__ = "outbound_messages"
    __table_args__ = (
        UniqueConstraint("channel_id", "inbound_message_id",
                         name="uq_outbound_messages_source"),
        CheckConstraint("recipient_type IN ('phone', 'lid', 'bsuid')",
                        name="valid_recipient_type"),
        CheckConstraint("length(btrim(recipient_value)) > 0",
                        name="recipient_not_empty"),
        CheckConstraint("length(btrim(inbound_message_id)) > 0",
                        name="source_not_empty"),
        CheckConstraint("jsonb_typeof(payload) = 'object'",
                        name="payload_is_object"),
        CheckConstraint("status IN ('pending', 'sending', 'sent', 'failed', 'unknown', 'expired')",
                        name="valid_status"),
        CheckConstraint("attempts >= 0", name="nonnegative_attempts"),
        CheckConstraint(
            "(status = 'sending' AND claim_token IS NOT NULL AND lease_expires_at IS NOT NULL)"
            " OR (status <> 'sending' AND claim_token IS NULL AND lease_expires_at IS NULL)",
            name="valid_claim",
        ),
        CheckConstraint(
            "(status = 'sent' AND sent_at IS NOT NULL)"
            " OR (status <> 'sent' AND sent_at IS NULL)",
            name="valid_sent_at",
        ),
        Index("ix_outbound_messages_pending", "available_at", "id",
              postgresql_where=text("status = 'pending'")),
        Index("ix_outbound_messages_pending_expiry", "channel_id", "expires_at", "id",
              postgresql_where=text("status = 'pending' AND expires_at IS NOT NULL")),
        Index("ix_outbound_messages_recipient_order", "channel_id",
              "recipient_type", "recipient_value", "id"),
        Index("ix_outbound_messages_sending_lease", "lease_expires_at",
              postgresql_where=text("status = 'sending'")),
        Index("ix_outbound_messages_status_updated", "status", "updated_at"),
        Index("ix_outbound_messages_channel_pending_id", "channel_id", "id",
              postgresql_where=text("status = 'pending'")),
        Index("ix_outbound_messages_channel_monitor", "channel_id", "status", "updated_at",
              postgresql_where=text("status IN ('pending','sending','unknown','failed')")),
        Index("ix_outbound_messages_channel_lookup_age", "channel_id",
              text("coalesce(sent_at, created_at)"), "id",
              postgresql_where=text("status IN ('sent','unknown') AND provider_outbound_message_id IS NOT NULL")),
    )

    # Monotonic sequence for FIFO ordering within the same conversation.
    # IDs may contain gaps after a rollback; that is expected.
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    channel_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("whatsapp_channels.id", ondelete="RESTRICT"),
        nullable=False,
    )
    inbound_message_id: Mapped[str] = mapped_column(String(255), nullable=False)
    recipient_type: Mapped[str] = mapped_column(String(20), nullable=False)
    recipient_value: Mapped[str] = mapped_column(String(255), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'pending'"),
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0"),
    )
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp(),
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    claim_token: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    provider_outbound_message_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True,
    )
    last_error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        server_default=func.clock_timestamp(), onupdate=func.clock_timestamp(),
    )
