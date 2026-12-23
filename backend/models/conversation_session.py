from datetime import datetime
from uuid import UUID, uuid4
from typing import Any

from sqlalchemy import (
    String,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    CheckConstraint,
    Index,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"

    __table_args__ = (
        ForeignKeyConstraint(
            ["channel_id", "salon_id"],
            [
                "salon_channels.channel_id",
                "salon_channels.salon_id"
            ],
            name="fk_conversation_sessions_salon_channel",
            ondelete="RESTRICT"
        ),
        UniqueConstraint(
            "channel_id",
            "sender_type",
            "sender",
            name="uq_conversation_sessions_sender"
        ),
        CheckConstraint(
            "sender_type IN ('phone', 'lid', 'bsuid')",
            name="valid_sender_type"
        ),
        CheckConstraint(
            "length(trim(sender)) > 0",
            name="valid_sender"
        ),
        CheckConstraint(
            "length(trim(state)) > 0",
            name="valid_state"
        ),
        CheckConstraint(
            "jsonb_typeof(context) = 'object'",
            name="valid_context"
        ),
        Index(
            "ix_conversation_sessions_expires_at",
            "expires_at"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4
    )

    channel_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey(
            "whatsapp_channels.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    salon_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        nullable=True
    )

    sender_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    sender: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    state: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default="idle"
    )

    context: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb")
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )