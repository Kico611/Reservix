"""Transactional Pro reminder enqueue and pre-dispatch validation.

No scheduler and no HTTP here. Caller owns transaction. Keep the durable ledger
when outbox rows are removed or delivery is ambiguous.
"""
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from core.platform_lifecycle_lock import lifecycle_shared

from models import Appointment
from models.outbound_message import OutboundMessage
from models.reminder import AppointmentReminder
from repositories.postgres import ChannelRepository
from repositories.postgres.outbox_repository import OutboxRepository
from services.postgres.messaging.reminder_service import ReminderService
from services.postgres.messaging.reminder_policy import CATCH_UP

REMINDER_KEY = "reminder_appointment_id"


class ReminderQueue:
    def __init__(self, session: Session):
        self.session = session
        self.service = ReminderService(session)
        self.outbox = OutboxRepository(session)

    def _now(self, now: datetime | None) -> datetime:
        if now is None:
            now = self.session.scalar(select(func.clock_timestamp()))
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware clock required")
        return now

    def enqueue_due(self, *, channel_id: UUID, limit: int = 100,
                    now: datetime | None = None) -> list[int]:
        """Enqueue only explicit channel's eligible reminders. No commit or HTTP.

        Competing schedulers lock the same appointment row; the ledger PK is
        the final duplicate barrier. Roll back the whole transaction on error.
        """
        lifecycle_shared(self.session, 'channel', channel_id)
        previews = self.service.preview_due(channel_id=channel_id,
                                             now=self._now(now), limit=limit)
        ids = []
        for preview in previews:
            locked = self.session.scalar(
                select(Appointment.id).where(Appointment.id == preview.appointment_id,
                    Appointment.channel_id == channel_id)
                .with_for_update(skip_locked=True, of=Appointment))
            if locked is None:
                continue
            # Fresh statement after locking; another transaction may have
            # cancelled the appointment or inserted its ledger in the meantime.
            current = self.service.preview_one(channel_id=channel_id,
                appointment_id=locked, now=self._now(now))
            if current is None:
                continue
            # The appointment is already locked; never extend past its start.
            starts_at = self.session.scalar(select(Appointment.starts_at).where(
                Appointment.id == locked, Appointment.channel_id == channel_id))
            if starts_at is None:
                continue
            message = self.outbox.enqueue(
                expires_at=min(starts_at, current.due_at + CATCH_UP),
                channel_id=channel_id,
                inbound_message_id=f"reminder:{locked}",
                recipient_type=current.recipient_type,
                recipient_value=current.recipient_value,
                text=current.text, options=[], allow_numeric_selection=False)
            # Assignment rather than in-place mutation for SQLAlchemy JSONB.
            message.payload = {**message.payload, REMINDER_KEY: str(locked)}
            self.session.add(AppointmentReminder(appointment_id=locked,
                channel_id=channel_id, outbox_message_id=message.id,
                due_at=current.due_at))
            self.session.flush()
            ids.append(message.id)
        return ids

    def can_dispatch(self, claim, *, now: datetime | None = None) -> bool:
        """Fresh fail-closed check of a claimed reminder, before network I/O.

        This is a snapshot: cancellation after the check may race with HTTP.
        """
        try:
            marker = claim.payload[REMINDER_KEY]
            appointment_id = UUID(marker)
        except (KeyError, TypeError, ValueError, AttributeError):
            return False
        row = self.session.scalar(select(OutboundMessage).where(
            OutboundMessage.id == claim.id,
            OutboundMessage.channel_id == claim.channel.id,
            OutboundMessage.status == "sending",
            OutboundMessage.claim_token == claim.token,
            OutboundMessage.lease_expires_at > func.clock_timestamp(),
        ).execution_options(populate_existing=True))
        if (row is None or row.payload != claim.payload
                or row.inbound_message_id != f"reminder:{appointment_id}"
                or row.recipient_type != claim.recipient.identifier_type
                or row.recipient_value != claim.recipient.identifier_value):
            return False
        ledger = self.session.scalar(select(AppointmentReminder).where(
            AppointmentReminder.appointment_id == appointment_id,
            AppointmentReminder.outbox_message_id == claim.id,
            AppointmentReminder.channel_id == claim.channel.id,
        ).execution_options(populate_existing=True))
        if ledger is None:
            return False
        current = self.service.preview_one(channel_id=claim.channel.id,
            appointment_id=appointment_id, now=self._now(now), include_recorded=True)
        if current is None:
            return False
        channel = ChannelRepository(self.session).get_by_id(claim.channel.id)
        if channel is None or channel.status != "active" or channel.channel_type != "dedicated":
            return False
        if (channel.provider != claim.channel.provider
                or channel.provider_channel_id != claim.channel.provider_channel_id
                or channel.credential_ref != claim.channel.credential_ref):
            return False
        # No stale recipient, schedule, names, or settings. A changed due time
        # is skipped rather than generating a second reminder for this booking.
        return (current.due_at == ledger.due_at
                and current.recipient_type == row.recipient_type
                and current.recipient_value == row.recipient_value
                and current.text == row.payload.get("text")
                and row.payload.get("options") == []
                and row.payload.get("allow_numeric_selection") is False)
