import asyncio
import logging
import time
from uuid import UUID

from integrations.whatsapp.v2.contracts import MessageOption, SendResult
from integrations.whatsapp.v2.whapi_status_parser import valid_provider_id
from integrations.whatsapp.v2.exceptions import (
    ChannelUnavailableError, CredentialError, InvalidMessageError,
    InvalidRecipientError, MessageDeliveryUnknownError, MessageRejectedError,
    UnsupportedProviderError,
)
from integrations.whatsapp.v2.gateway import WhatsAppGateway
from repositories.postgres.outbox_dispatch_repository import (
    ClaimedMessage, OutboxDispatchRepository,
)

logger = logging.getLogger(__name__)


class ReminderNotEligibleError(Exception):
    """Claimed reminder failed its final pre-send check."""


class OutboxClaimNotSendable(Exception):
    """Claim expired or lost before any provider request was made."""


class OutboxWorker:
    """One in-flight send per worker. No network calls in DB transactions."""

    def __init__(self, *, session_factory, gateway: WhatsAppGateway,
                 channel_id: UUID | None = None, lease_seconds: int = 120,
                 send_timeout: float = 30.0, poll_seconds: float = 0.5,
                 max_attempts: int = 4, retry_http_429: bool = False,
                 force_text: bool = False):
        if send_timeout <= 0 or lease_seconds <= send_timeout + 10:
            raise ValueError("Lease must exceed send timeout by more than 10 seconds")
        if poll_seconds <= 0 or not 1 <= max_attempts <= 10:
            raise ValueError("Invalid worker configuration")
        self.session_factory = session_factory
        self.gateway = gateway
        self.channel_id = channel_id
        self.lease_seconds = lease_seconds
        self.send_timeout = send_timeout
        self.poll_seconds = poll_seconds
        self.max_attempts = max_attempts
        self.retry_http_429 = retry_http_429
        self.force_text = force_text
        self._run_lock = asyncio.Lock()

    def _claim(self):
        with self.session_factory.begin() as session:
            repo = OutboxDispatchRepository(session)
            repo.recover_expired(channel_id=self.channel_id)
            return repo.claim_next(lease_seconds=self.lease_seconds,
                                   channel_id=self.channel_id)

    def _finish(self, claim, operation, *args, **kwargs):
        with self.session_factory.begin() as session:
            repo = OutboxDispatchRepository(session)
            return getattr(repo, operation)(claim, *args, **kwargs)

    async def _record(self, claim, operation, *args, **kwargs):
        # Never resend if recording the outcome fails. The committed claim
        # will expire into unknown, even after a process crash.
        applied = await asyncio.to_thread(self._finish, claim, operation, *args, **kwargs)
        if not applied:
            logger.warning("Outbox outcome not applied; expired/stale claim id=%s", claim.id)

    def _reminder_can_dispatch(self, claim: ClaimedMessage) -> bool:
        # Lazy import keeps normal webhook traffic independent of reminder code.
        from services.postgres.messaging.reminder_queue import ReminderQueue
        with self.session_factory.begin() as session:
            return ReminderQueue(session).can_dispatch(claim)

    def _prepare_send(self, claim: ClaimedMessage) -> bool:
        with self.session_factory.begin() as session:
            return OutboxDispatchRepository(session).prepare_send(claim)

    async def _send(self, claim: ClaimedMessage) -> SendResult:
        payload = claim.payload
        if "reminder_appointment_id" in payload:
            if not await asyncio.to_thread(self._reminder_can_dispatch, claim):
                raise ReminderNotEligibleError()
        try:
            if payload["version"] != 1:
                raise ValueError("Unsupported payload version")
            text = payload["text"]
            allow_numeric = payload["allow_numeric_selection"]
            options = [MessageOption(**option) for option in payload["options"]]
            if not isinstance(text, str) or not text.strip() or type(allow_numeric) is not bool:
                raise ValueError("Invalid payload")
        except (KeyError, TypeError, ValueError):
            raise InvalidMessageError("Invalid persisted outbox payload") from None
        # Last DB fence, after reminder and payload validation and before HTTP.
        if not await asyncio.to_thread(self._prepare_send, claim):
            raise OutboxClaimNotSendable()
        if not options or (self.force_text and not allow_numeric):
            # Confirmation text already contains its unique confirmation code.
            # Do not advertise numbered choices that the engine rejects.
            if options and not allow_numeric:
                text += "\n\nZa povratak napišite Natrag, a za odustajanje Odustani."
            return await self.gateway.send_text(channel=claim.channel,
                                                recipient=claim.recipient, text=text)
        return await self.gateway.send_menu(
            channel=claim.channel, recipient=claim.recipient, text=text,
            options=options, force_text=self.force_text,
        )

    async def run_once(self) -> bool:
        """Process at most one claimed message; true means work was attempted."""
        async with self._run_lock:
            return await self._run_once()

    async def _run_once(self) -> bool:
        started = time.monotonic()
        claim = await asyncio.to_thread(self._claim)
        if claim is None:
            return False
        # Conservative guard against a delayed claim/commit before HTTP starts.
        if time.monotonic() - started + self.send_timeout + 5 >= self.lease_seconds:
            await self._record(claim, "mark_unknown", "claim_too_old")
            return True
        try:
            result = await asyncio.wait_for(self._send(claim), timeout=self.send_timeout)
        except asyncio.CancelledError:
            # Cancellation might happen after the provider accepted the request.
            # Normal shutdown uses a stop event rather than task.cancel().
            try:
                await self._record(claim, "mark_unknown", "worker_cancelled")
            except Exception:
                logger.error("Outbox cancellation outcome not recorded id=%s", claim.id)
            raise
        except OutboxClaimNotSendable:
            # Expiry was committed by prepare_send, or the claim is stale.
            # Do not overwrite the terminal row or another worker's outcome.
            pass
        except ReminderNotEligibleError:
            await self._record(claim, "mark_failed", "reminder_not_eligible")
        except MessageRejectedError as exc:
            code = f"http_{exc.status_code}"
            if (exc.status_code == 429 and self.retry_http_429
                    and claim.attempts < self.max_attempts):
                # Opt-in only after provider semantics have been verified.
                delay = min(300, 15 * 2 ** (claim.attempts - 1))
                await self._record(claim, "schedule_retry_after_rate_limit", delay_seconds=delay, error_code=code)
            else:
                await self._record(claim, "mark_failed", code)
        except (ChannelUnavailableError, CredentialError, InvalidMessageError,
                InvalidRecipientError, UnsupportedProviderError) as exc:
            await self._record(claim, "mark_failed", type(exc).__name__)
        except (MessageDeliveryUnknownError, TimeoutError):
            await self._record(claim, "mark_unknown", "delivery_unknown")
        except Exception:
            # Unexpected exceptions are conservatively ambiguous. Avoid
            # logging raw response bodies, identifiers, message text or tokens.
            logger.error("Unexpected outbox send error id=%s", claim.id)
            await self._record(claim, "mark_unknown", "unexpected_send_error")
        else:
            if (not isinstance(result, SendResult) or result.channel_id != claim.channel.id
                    or not valid_provider_id(result.message_id)):
                await self._record(claim, "mark_unknown", "invalid_send_result")
            else:
                await self._record(claim, "mark_sent_with_receipts", result.message_id, result.provider_status)
        return True

    async def run_forever(self, stop: asyncio.Event) -> None:
        """Stop claiming on signal and finish the current attempt before exit."""
        while not stop.is_set():
            try:
                worked = await self.run_once()
            except Exception:
                logger.error("Outbox DB/worker operation failed; waiting before next poll")
                worked = False
            if not worked and not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.poll_seconds)
                except TimeoutError:
                    pass
