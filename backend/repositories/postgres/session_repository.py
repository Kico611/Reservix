import json
import re

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from typing import Any

from sqlalchemy import select, delete
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from models import (
    ConversationSession,
    WhatsAppChannel,
    SalonChannel,
    Salon,
    Tenant,
)


class SessionRepository:

    SENDER_TYPES = {
        "phone",
        "lid",
        "bsuid"
    }

    DEFAULT_TIMEOUT_SECONDS = 600

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _validate_timeout(timeout_seconds: int):

        if timeout_seconds <= 0:
            raise ValueError("Invalid session timeout")

    def _normalize_sender(
        self,
        sender_type: str,
        sender: str
    ) -> tuple[str, str]:

        sender_type = sender_type.strip().lower()
        sender = sender.strip()

        if sender_type not in self.SENDER_TYPES:
            raise ValueError("Invalid sender type")

        if not sender or len(sender) > 255:
            raise ValueError("Invalid sender")

        if sender_type == "phone":

            if not re.fullmatch(
                r"\+[1-9][0-9]{1,14}",
                sender
            ):
                raise ValueError("Invalid phone number")

        return sender_type, sender

    @staticmethod
    def _normalize_context(
        context: dict[str, Any]
    ) -> dict[str, Any]:

        if not isinstance(context, dict):
            raise ValueError(
                "Session context must be a dictionary"
            )

        try:
            return json.loads(
                json.dumps(
                    context,
                    allow_nan=False
                )
            )

        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Session context must be JSON serializable"
            ) from exc

    def _channel_is_active(
        self,
        channel_id: UUID
    ) -> bool:

        stmt = select(WhatsAppChannel.id).where(
            WhatsAppChannel.id == channel_id,
            WhatsAppChannel.status == "active"
        )

        return bool(
            self.session.scalar(select(stmt.exists()))
        )

    def _salon_is_available(
        self,
        channel_id: UUID,
        salon_id: UUID
    ) -> bool:

        stmt = (
            select(SalonChannel.salon_id)
            .join(
                Salon,
                Salon.id == SalonChannel.salon_id
            )
            .join(
                Tenant,
                Tenant.id == Salon.tenant_id
            )
            .join(
                WhatsAppChannel,
                WhatsAppChannel.id == SalonChannel.channel_id
            )
            .where(
                SalonChannel.channel_id == channel_id,
                SalonChannel.salon_id == salon_id,
                SalonChannel.is_active.is_(True),
                Salon.is_active.is_(True),
                Tenant.status == "active",
                WhatsAppChannel.status == "active"
            )
        )

        return bool(
            self.session.scalar(select(stmt.exists()))
        )

    def _get(
        self,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        lock: bool = False
    ) -> ConversationSession | None:

        stmt = (
            select(ConversationSession)
            .where(
                ConversationSession.channel_id == channel_id,
                ConversationSession.sender_type == sender_type,
                ConversationSession.sender == sender
            )
            .execution_options(populate_existing=True)
        )

        if lock:
            stmt = stmt.with_for_update()

        return self.session.scalars(
            stmt
        ).one_or_none()

    def get_active(
        self,
        channel_id: UUID,
        sender_type: str,
        sender: str
    ) -> ConversationSession | None:

        sender_type, sender = self._normalize_sender(
            sender_type,
            sender
        )

        if not self._channel_is_active(channel_id):
            return None

        record = self._get(
            channel_id,
            sender_type,
            sender
        )

        if record is None:
            return None

        if record.expires_at <= self._now():
            return None

        if record.salon_id is not None:

            if not self._salon_is_available(
                channel_id,
                record.salon_id
            ):
                return None

        return record

    def get_or_create(
        self,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    ) -> ConversationSession:

        self._validate_timeout(timeout_seconds)

        sender_type, sender = self._normalize_sender(
            sender_type,
            sender
        )

        if not self._channel_is_active(channel_id):
            raise ValueError("Channel is not active")

        # Atomsko kreiranje sesije.
        # Duplicirana sesija nece biti kreirana.
        stmt = (
            insert(ConversationSession)
            .values(
                id=uuid4(),
                channel_id=channel_id,
                sender_type=sender_type,
                sender=sender,
                state="idle",
                context={},
                expires_at=(
                    self._now()
                    + timedelta(seconds=timeout_seconds)
                )
            )
            .on_conflict_do_nothing(
                index_elements=[
                    "channel_id",
                    "sender_type",
                    "sender"
                ]
            )
        )

        # Maintenance can delete an expired row in the gap between INSERT
        # ON CONFLICT DO NOTHING and SELECT FOR UPDATE. Retry the upsert once.
        # The normal row lock still protects the remainder of this transaction.
        record = None
        for _ in range(2):
            self.session.execute(stmt)
            record = self._get(channel_id, sender_type, sender, lock=True)
            if record is not None:
                break

        if record is None:
            raise RuntimeError(
                "Conversation session could not be loaded"
            )

        if not self._channel_is_active(channel_id):
            raise ValueError("Channel is not active")

        now = self._now()

        # Istekla sesija zapocinje novi razgovor
        should_reset = record.expires_at <= now

        # Salon vise nije dostupan na ovom kanalu
        if record.salon_id is not None:

            if not self._salon_is_available(
                channel_id,
                record.salon_id
            ):
                should_reset = True

        if should_reset:
            record.state = "idle"
            record.context = {}
            record.salon_id = None

        # Produzavanje sesije nakon aktivnosti
        record.expires_at = (
            now + timedelta(seconds=timeout_seconds)
        )

        self.session.flush()

        return record

    def save(
        self,
        *,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        state: str,
        context: dict[str, Any],
        salon_id: UUID | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    ) -> ConversationSession:

        self._validate_timeout(timeout_seconds)

        sender_type, sender = self._normalize_sender(
            sender_type,
            sender
        )

        state = state.strip()

        if not state or len(state) > 50:
            raise ValueError("Invalid session state")

        context = self._normalize_context(context)

        if not self._channel_is_active(channel_id):
            raise ValueError("Channel is not active")

        record = self._get(
            channel_id,
            sender_type,
            sender,
            lock=True
        )

        if record is None:
            raise ValueError("Session not found")

        if record.expires_at <= self._now():
            raise ValueError("Session has expired")

        if salon_id is not None:

            if not self._salon_is_available(
                channel_id,
                salon_id
            ):
                raise ValueError(
                    "Salon is not available on this channel"
                )

        record.state = state
        record.context = context
        record.salon_id = salon_id

        record.expires_at = (
            self._now()
            + timedelta(seconds=timeout_seconds)
        )

        self.session.flush()

        return record

    def reset(
        self,
        channel_id: UUID,
        sender_type: str,
        sender: str,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    ) -> ConversationSession:

        record = self.get_or_create(
            channel_id,
            sender_type,
            sender,
            timeout_seconds
        )

        record.state = "idle"
        record.context = {}
        record.salon_id = None

        self.session.flush()

        return record

    def delete_expired(self) -> int:

        stmt = (
            delete(ConversationSession)
            .where(
                ConversationSession.expires_at <= self._now()
            )
            .execution_options(
                synchronize_session="fetch"
            )
        )

        result = self.session.execute(stmt)

        self.session.flush()

        return result.rowcount