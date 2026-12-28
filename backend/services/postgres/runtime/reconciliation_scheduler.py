"""Bounded automatic delivery lookup. No sending or outbox mutation."""
import asyncio
import logging
import re
from dataclasses import dataclass
from uuid import UUID

import httpx
from sqlalchemy import and_, func, or_, select

from integrations.whatsapp.v2.exceptions import CredentialError
from integrations.whatsapp.v2.whapi_message_lookup import MessageLookupError
from models.delivery_receipt import DeliveryReceipt
from models.delivery_reconciliation_job import DeliveryReconciliationJob as Job
from models.outbound_message import OutboundMessage as Outbox
from models.whatsapp_channel import WhatsAppChannel
from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
from services.postgres.messaging.delivery_reconciliation import DeliveryReconciliation
from services.postgres.messaging.reconciliation_policy import (
    MIN_AGE, MAX_AGE, CHANNEL_INTERVAL, MAX_ATTEMPTS, TERMINAL, next_check, channel_pause,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LookupClaim:
    outbox_id: int
    attempts: int


class ReconciliationScheduler:
    def __init__(self, *, session_factory, channel_id: UUID, poll_seconds=60.0):
        if poll_seconds <= 0:
            raise ValueError('Invalid poll interval')
        self.session_factory = session_factory
        self.channel_id = channel_id
        self.poll_seconds = poll_seconds

    def _claim(self):
        with self.session_factory.begin() as session:
            # Channel-wide transactional coordination. The committed timestamp
            # reserves capacity BEFORE GET; a crash consumes an attempt safely.
            acquired = session.scalar(select(func.pg_try_advisory_xact_lock(
                func.hashtextextended('reservix:delivery-lookup:' + str(self.channel_id), 0))))
            if not acquired:
                return None
            now = session.scalar(select(func.clock_timestamp()))
            channel = session.get(WhatsAppChannel, self.channel_id)
            if channel is None or channel.status != 'active' or channel.provider != 'whapi':
                return None
            if ChannelCircuitRepository(session).is_blocked(self.channel_id):
                return None
            blocked = select(Job.outbox_id).join(Outbox, Outbox.id == Job.outbox_id).where(
                Outbox.channel_id == self.channel_id,
                or_(Job.last_attempt_at > now - CHANNEL_INTERVAL, Job.pause_until > now),
            ).exists()
            if session.scalar(select(blocked)):
                return None
            terminal = select(DeliveryReceipt.status).where(
                DeliveryReceipt.channel_id == Outbox.channel_id,
                DeliveryReceipt.provider_message_id == Outbox.provider_outbound_message_id,
                DeliveryReceipt.status.in_(TERMINAL),
            ).correlate(Outbox).exists()
            age = func.coalesce(Outbox.sent_at, Outbox.created_at)
            stmt = select(Outbox.id, Job).outerjoin(Job, Job.outbox_id == Outbox.id).where(
                Outbox.channel_id == self.channel_id,
                Outbox.status.in_(('sent', 'unknown')),
                Outbox.provider_outbound_message_id.is_not(None),
                age >= now - MAX_AGE, age <= now - MIN_AGE,
                ~terminal,
                or_(Job.outbox_id.is_(None), and_(Job.attempts < MAX_ATTEMPTS, Job.next_check_at <= now)),
            ).order_by(func.coalesce(Job.next_check_at, age), Outbox.id).limit(1).with_for_update(of=Outbox, skip_locked=True)
            pair = session.execute(stmt).one_or_none()
            if pair is None:
                return None
            outbox_id, job = pair
            if job is None:
                job = Job(outbox_id=outbox_id, attempts=1, last_attempt_at=now,
                          next_check_at=next_check(now, 1))
                session.add(job)
            else:
                job.attempts += 1
                job.last_attempt_at = now
                job.next_check_at = next_check(now, job.attempts)
                job.last_error_code = None
                job.pause_until = None
            session.flush()
            return LookupClaim(outbox_id, job.attempts)

    def _record_error(self, claim, code):
        with self.session_factory.begin() as session:
            job = session.get(Job, claim.outbox_id, with_for_update=True)
            if job is None or job.attempts != claim.attempts:
                return
            job.last_error_code = code
            ChannelCircuitRepository(session).record_error(self.channel_id, code)
            pause = channel_pause(code)
            if pause:
                job.pause_until = session.scalar(select(func.clock_timestamp())) + pause

    def run_once(self):
        claim = self._claim()
        if claim is None:
            return False
        try:
            with httpx.Client(follow_redirects=False, trust_env=False) as client:
                service = DeliveryReconciliation(session_factory=self.session_factory, client=client)
                # A webhook may have provided terminal evidence after claim.
                _, current = service.preview(channel_id=self.channel_id, outbox_id=claim.outbox_id)
                if current in TERMINAL:
                    return True
                service.reconcile(channel_id=self.channel_id, outbox_id=claim.outbox_id)
        except CredentialError:
            self._record_error(claim, 'credential_unavailable')
        except MessageLookupError as exc:
            # The adapter produces stable codes. Do not persist arbitrary exception text.
            code = str(exc)
            if not (code in {'invalid_provider_id', 'lookup_network_error', 'invalid_lookup_response',
                             'lookup_identity_mismatch', 'unsupported_lookup_status',
                             'outbox_not_found', 'channel_unavailable', 'outbox_not_eligible',
                             'no_provider_id', 'outbox_changed_during_lookup'}
                    or re.fullmatch(r'lookup_http_[1-5][0-9]{2}', code)):
                code = 'lookup_error'
            self._record_error(claim, code)
        return True

    async def run_forever(self, stop: asyncio.Event):
        while not stop.is_set():
            try:
                await asyncio.to_thread(self.run_once)
            except Exception:
                logger.error('Delivery reconciliation cycle failed')
            if not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.poll_seconds)
                except TimeoutError:
                    pass
