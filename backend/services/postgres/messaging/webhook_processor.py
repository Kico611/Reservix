from dataclasses import dataclass
from typing import Callable
from uuid import UUID

from sqlalchemy.orm import Session
from core.platform_lifecycle_lock import lifecycle_shared

from integrations.whatsapp.v2.contracts import (
    ChannelConfig,
    IncomingMessage,
)

from integrations.whatsapp.v2.exceptions import (
    ChannelUnavailableError,
)

from repositories.postgres import (
    ChannelRepository,
    ProcessedMessageRepository,
)


from integrations.whatsapp.v2.whapi_status_parser import StatusReceipt
from repositories.postgres.delivery_receipt_repository import DeliveryReceiptRepository
from repositories.postgres.inbound_freshness_repository import InboundFreshnessRepository
from repositories.postgres.rate_limit_repository import RateLimitRepository
from core.rate_limit_policy import InboundRateLimited, inbound_channel_quota, sender_quota


MessageHandler = Callable[
    [Session, ChannelConfig, IncomingMessage],
    None
]


@dataclass(frozen=True)
class WebhookProcessingResult:

    processed: int
    duplicates: int
    ignored: int = 0


class WebhookProcessor:

    def __init__(
        self,
        *,
        session_factory,
        message_handler: MessageHandler,
        clock=None
    ):

        self.session_factory = session_factory
        self.message_handler = message_handler
        self.clock = clock

    @staticmethod
    def _load_channel(
        session: Session,
        channel_id: UUID
    ) -> ChannelConfig | None:

        repository = ChannelRepository(session)

        channel = repository.get_by_id(
            channel_id
        )

        if channel is None:
            return None

        return ChannelConfig(
            id=channel.id,
            provider=channel.provider,
            provider_channel_id=(
                channel.provider_channel_id
            ),
            credential_ref=channel.credential_ref,
            status=channel.status
        )

    def get_channel(
        self,
        channel_id: UUID
    ) -> ChannelConfig | None:

        with self.session_factory() as session:

            return self._load_channel(
                session,
                channel_id
            )

    def process_message(
        self,
        *,
        channel: ChannelConfig,
        message: IncomingMessage
    ) -> bool:
        if message.channel_id != channel.id:
            raise ValueError("Message belongs to another channel")
        self._admit_batch(channel, 1)
        return self._process_message(channel=channel, message=message) == "processed"

    def _admit_batch(self, channel, count):
        if not count:
            return
        # Charge authenticated traffic including duplicate/stale events. A
        # separate short transaction avoids serializing business work by channel.
        with self.session_factory.begin() as session:
            current = self._load_channel(session, channel.id)
            if (current is None or current.status != "active"
                    or current.provider != channel.provider
                    or current.provider_channel_id != channel.provider_channel_id):
                raise ChannelUnavailableError("WhatsApp channel is unavailable")
            delay = RateLimitRepository(session).consume((inbound_channel_quota(channel.id),), cost=count)
            if delay:
                raise InboundRateLimited(delay)

    def _process_message(self, *, channel: ChannelConfig, message: IncomingMessage) -> str:

        if message.channel_id != channel.id:

            raise ValueError(
                "Message belongs to another channel"
            )

        with self.session_factory.begin() as session:

            # Fence status transitions before reading channel availability.
            lifecycle_shared(session, 'channel', channel.id)
            current_channel = self._load_channel(
                session,
                channel.id
            )

            if (
                current_channel is None
                or current_channel.status != "active"
                or current_channel.provider
                != channel.provider
                or current_channel.provider_channel_id
                != channel.provider_channel_id
            ):

                raise ChannelUnavailableError(
                    "WhatsApp channel is unavailable"
                )

            repository = ProcessedMessageRepository(
                session
            )

            claimed = repository.claim(
                channel.id,
                message.provider_message_id
            )

            if not claimed:
                return "duplicate"

            freshness = InboundFreshnessRepository(session)
            # Roll back the watermark if a fresh message is suppressed by the
            # sender budget. The outer dedup claim is retained and marked ignored.
            with session.begin_nested() as decision:
                reason = freshness.check(message, clock=self.clock)
                if reason is None:
                    quota = sender_quota(channel.id, message.sender.identifier_type,
                                         message.sender.identifier_value)
                    if RateLimitRepository(session).consume((quota,)):
                        decision.rollback()
                        reason = "rate_limited"
            if reason is not None:
                freshness.mark_ignored(message, reason)
                return "ignored"

            # Poslovna logika mora koristiti istu
            # sesiju i ne smije samostalno commitati.
            self.message_handler(
                session,
                current_channel,
                message
            )

        # Commit je uspjesno zavrsen.
        return "processed"

    def process_status_batch(
        self, *, channel: ChannelConfig, receipts: tuple[StatusReceipt, ...],
    ) -> WebhookProcessingResult:
        # Entire batch committed before acknowledging it. No conversation handling.
        with self.session_factory.begin() as session:
            current = self._load_channel(session, channel.id)
            if (current is None or current.status != "active"
                    or current.provider != channel.provider
                    or current.provider_channel_id != channel.provider_channel_id):
                raise ChannelUnavailableError("WhatsApp channel is unavailable")
            repo = DeliveryReceiptRepository(session)
            processed = 0
            # Consistent key order reduces deadlocks between overlapping batches.
            for receipt in sorted(receipts, key=lambda r: (r.provider_message_id, r.status.value)):
                processed += int(repo.record(channel_id=channel.id,
                    provider_message_id=receipt.provider_message_id,
                    status=receipt.status, occurred_at=receipt.occurred_at))
        return WebhookProcessingResult(processed=processed, duplicates=len(receipts) - processed)

    def process_batch(
        self,
        *,
        channel: ChannelConfig,
        messages: tuple[IncomingMessage, ...]
    ) -> WebhookProcessingResult:

        if any(message.channel_id != channel.id for message in messages):
            raise ValueError("Message belongs to another channel")
        self._admit_batch(channel, len(messages))
        processed = duplicates = ignored = 0
        for message in messages:
            outcome = self._process_message(channel=channel, message=message)
            if outcome == "processed":
                processed += 1
            elif outcome == "duplicate":
                duplicates += 1
            else:
                ignored += 1
        return WebhookProcessingResult(processed=processed, duplicates=duplicates, ignored=ignored)