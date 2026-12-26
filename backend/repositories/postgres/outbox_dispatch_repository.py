from copy import deepcopy
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, aliased

from models.outbound_message import OutboundMessage
from models.whatsapp_channel import WhatsAppChannel
from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
from repositories.postgres.channel_repository import ChannelRepository
from integrations.whatsapp.v2.contracts import ChannelConfig, WhatsAppRecipient
from core.outbox_expiration_policy import LEGACY_TTL
from core.rate_limit_policy import outbound_quotas
from repositories.postgres.rate_limit_repository import RateLimitRepository


@dataclass(frozen=True)
class ClaimedMessage:
    id: int
    token: UUID
    attempts: int
    channel: ChannelConfig
    recipient: WhatsAppRecipient
    payload: dict


class OutboxDispatchRepository:
    """Short DB transactions only; the caller owns commit/rollback."""

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _deadline(row):
        # Legacy rows had no expiry. Do not let them live indefinitely.
        return func.coalesce(row.expires_at, row.created_at + LEGACY_TTL)

    def expire_pending(self, *, limit: int = 100,
                       channel_id: UUID | None = None) -> int:
        """Bounded, channel-scoped sweep; safe even with an open circuit."""
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid expiry batch size")
        row = OutboundMessage
        deadline = self._deadline(row)
        stmt = select(row.id).where(row.status == "pending", deadline <= func.clock_timestamp())
        if channel_id is not None:
            stmt = stmt.where(row.channel_id == channel_id)
        ids = list(self.session.scalars(stmt.order_by(deadline, row.id).limit(limit)
                   .with_for_update(skip_locked=True, of=row)))
        if not ids:
            return 0
        result = self.session.execute(update(row).where(
            row.id.in_(ids), row.status == "pending", deadline <= func.clock_timestamp(),
        ).values(status="expired", last_error_code="message_expired",
                 updated_at=func.clock_timestamp()).returning(row.id))
        return len(result.scalars().all())

    def prepare_send(self, claim: ClaimedMessage) -> bool:
        """Fence a claim just before HTTP. Expire only if we have not sent it."""
        row = OutboundMessage
        message = self.session.scalar(select(row).where(
            row.id == claim.id, row.channel_id == claim.channel.id,
            row.status == "sending", row.claim_token == claim.token,
            row.lease_expires_at > func.clock_timestamp(),
        ).with_for_update(of=row).execution_options(populate_existing=True))
        if message is None:
            return False
        now = self.session.scalar(select(func.clock_timestamp()))
        if message.lease_expires_at <= now:
            return False
        deadline = message.expires_at or (message.created_at + LEGACY_TTL)
        if deadline <= now:
            self._finish(claim, status="expired", error_code="message_expired")
            return False
        channel = ChannelRepository(self.session).get_by_id(claim.channel.id)
        if channel is None or (channel.provider, channel.provider_channel_id, channel.credential_ref) != (
                claim.channel.provider, claim.channel.provider_channel_id, claim.channel.credential_ref):
            self._finish(claim, status="failed", error_code="channel_configuration_changed")
            return False
        if channel.status != "active" or ChannelCircuitRepository(self.session).is_blocked(claim.channel.id):
            # No HTTP has happened for this claim. Requeue only here, never an unknown outcome.
            self._finish(claim, status="pending", error_code="channel_hold_before_send", retry_seconds=1)
            return False
        delay = RateLimitRepository(self.session).consume(outbound_quotas(claim.channel.id, channel.provider))
        if delay:
            # No HTTP occurred. Local backpressure is not a delivery attempt or circuit failure.
            self._finish(claim, status="pending", error_code="local_rate_limit",
                         retry_seconds=delay, release_attempt=True)
            return False
        # The quota row may have been locked by another worker. Recheck the
        # deadline, lease and channel after waiting for the budget, before HTTP.
        now = self.session.scalar(select(func.clock_timestamp()))
        if message.lease_expires_at <= now:
            return False
        if deadline <= now:
            self._finish(claim, status="expired", error_code="message_expired")
            return False
        self.session.refresh(channel)
        if (channel.provider, channel.provider_channel_id, channel.credential_ref) != (
                claim.channel.provider, claim.channel.provider_channel_id, claim.channel.credential_ref):
            self._finish(claim, status="failed", error_code="channel_configuration_changed")
            return False
        if channel.status != "active" or ChannelCircuitRepository(self.session).is_blocked(claim.channel.id):
            self._finish(claim, status="pending", error_code="channel_hold_before_send",
                         retry_seconds=1, release_attempt=True)
            return False
        return True

    def claim_next(self, *, lease_seconds: int = 120,
                   channel_id: UUID | None = None) -> ClaimedMessage | None:
        if lease_seconds <= 0:
            raise ValueError("Lease must be positive")
        self.expire_pending(channel_id=channel_id)
        row = OutboundMessage
        older = aliased(OutboundMessage)
        # An earlier pending (even in backoff) or sending row blocks
        # later rows for this recipient, but not other recipients.
        blocked = select(older.id).where(
            older.channel_id == row.channel_id,
            older.recipient_type == row.recipient_type,
            older.recipient_value == row.recipient_value,
            older.id < row.id,
            older.status.in_(("pending", "sending")),
        ).correlate(row).exists()
        stmt = select(row).where(
            row.status == "pending",
            row.available_at <= func.clock_timestamp(),
            self._deadline(row) > func.clock_timestamp(),
            ~blocked,
            ~ChannelCircuitRepository.blocked(row.channel_id),
            select(WhatsAppChannel.id).where(WhatsAppChannel.id == row.channel_id,
                WhatsAppChannel.status == "active").correlate(row).exists(),
        )
        if channel_id is not None:
            stmt = stmt.where(row.channel_id == channel_id)
        message = self.session.scalars(
            stmt.order_by(row.id).limit(1).with_for_update(skip_locked=True, of=row)
            .execution_options(populate_existing=True)
        ).one_or_none()
        if message is None:
            return None
        channel = ChannelRepository(self.session).get_by_id(message.channel_id)
        if channel is None:
            raise RuntimeError("Missing outbox channel")
        now = self.session.scalar(select(func.clock_timestamp()))
        token = uuid4()
        message.status = "sending"
        message.attempts += 1
        message.claim_token = token
        message.lease_expires_at = now + timedelta(seconds=lease_seconds)
        message.updated_at = now
        self.session.flush()
        return ClaimedMessage(
            id=message.id, token=token, attempts=message.attempts,
            channel=ChannelConfig(
                id=channel.id, provider=channel.provider,
                provider_channel_id=channel.provider_channel_id,
                credential_ref=channel.credential_ref, status=channel.status,
            ),
            recipient=WhatsAppRecipient(message.recipient_type, message.recipient_value),
            payload=deepcopy(message.payload),
        )

    def _finish(self, claim: ClaimedMessage, *, status: str,
                error_code: str | None = None, provider_id: str | None = None,
                retry_seconds: int = 0, release_attempt: bool = False) -> bool:
        now = func.clock_timestamp()
        values = dict(
            status=status, claim_token=None, lease_expires_at=None,
            last_error_code=error_code, updated_at=now,
            sent_at=now if status == "sent" else None,
            provider_outbound_message_id=provider_id,
        )
        if status == "pending":
            values["available_at"] = now + timedelta(seconds=retry_seconds)
        if release_attempt:
            if status != "pending":
                raise ValueError("Only an unsent deferred claim can release an attempt")
            values["attempts"] = OutboundMessage.attempts - 1
        stmt = update(OutboundMessage).where(
            OutboundMessage.id == claim.id,
            OutboundMessage.status == "sending",
            OutboundMessage.claim_token == claim.token,
            OutboundMessage.lease_expires_at > now,
        ).values(**values).returning(OutboundMessage.id)
        return self.session.execute(stmt).scalar_one_or_none() is not None

    def mark_sent(self, claim: ClaimedMessage, provider_id: str) -> bool:
        if not isinstance(provider_id, str) or not 1 <= len(provider_id) <= 255:
            raise ValueError("Invalid provider message ID")
        return self._finish(claim, status="sent", provider_id=provider_id)

    def mark_sent_with_receipts(self, claim: ClaimedMessage, provider_id: str,
                                provider_status: str | None) -> bool:
        from integrations.whatsapp.v2.whapi_status_parser import normalize_provider_status
        from repositories.postgres.delivery_receipt_repository import DeliveryReceiptRepository
        # The caller owns this transaction. Never write evidence for a stale claim.
        if not self.mark_sent(claim, provider_id):
            return False
        repo = DeliveryReceiptRepository(self.session)
        scope = dict(channel_id=claim.channel.id, provider_message_id=provider_id)
        repo.record(**scope, status="accepted")
        status = normalize_provider_status(provider_status)
        if status is not None and status != "accepted":
            repo.record(**scope, status=status)
        return True

    def mark_failed(self, claim: ClaimedMessage, error_code: str) -> bool:
        applied = self._finish(claim, status="failed", error_code=error_code)
        if applied:
            ChannelCircuitRepository(self.session).record_error(claim.channel.id, error_code)
        return applied

    def mark_unknown(self, claim: ClaimedMessage, error_code: str) -> bool:
        applied = self._finish(claim, status="unknown", error_code=error_code)
        if applied:
            ChannelCircuitRepository(self.session).record_error(claim.channel.id, error_code)
        return applied

    def schedule_retry(self, claim: ClaimedMessage, *, delay_seconds: int,
                       error_code: str) -> bool:
        if delay_seconds <= 0:
            raise ValueError("Retry delay must be positive")
        return self._finish(claim, status="pending", error_code=error_code,
                            retry_seconds=delay_seconds)

    def schedule_retry_after_rate_limit(self, claim: ClaimedMessage, *, delay_seconds: int,
                                        error_code: str) -> bool:
        # Legacy explicit opt-in only; normal runtime keeps retry_http_429=False.
        applied = self.schedule_retry(claim, delay_seconds=delay_seconds, error_code=error_code)
        if applied:
            ChannelCircuitRepository(self.session).record_error(claim.channel.id, error_code)
        return applied

    def recover_expired(self, *, limit: int = 100,
                        channel_id: UUID | None = None) -> int:
        if limit <= 0:
            raise ValueError("Recovery limit must be positive")
        row = OutboundMessage
        stmt = select(row.id).where(
            row.status == "sending", row.lease_expires_at <= func.clock_timestamp(),
        )
        if channel_id is not None:
            stmt = stmt.where(row.channel_id == channel_id)
        ids = list(self.session.scalars(
            stmt.order_by(row.lease_expires_at, row.id).limit(limit)
            .with_for_update(skip_locked=True, of=row)
        ))
        if not ids:
            return 0
        result = self.session.execute(update(row).where(
            row.id.in_(ids), row.status == "sending",
            row.lease_expires_at <= func.clock_timestamp(),
        ).values(
            status="unknown", claim_token=None, lease_expires_at=None,
            last_error_code="lease_expired", updated_at=func.clock_timestamp(),
        ).returning(row.id))
        return len(result.scalars().all())
