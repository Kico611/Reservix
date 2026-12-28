"""Read-only provider checks with durable health-owned sending holds. No provider mutations."""
import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
from integrations.whatsapp.v2.exceptions import CredentialError
from integrations.whatsapp.v2.whapi_channel_health import ChannelHealth, HealthObservation, check_whapi_health
from models.channel_health_schedule import ChannelHealthSchedule
from models.whatsapp_channel import WhatsAppChannel
from repositories.postgres.channel_health_repository import ChannelHealthRepository
from repositories.postgres.channel_recovery_repository import ChannelRecoveryRepository

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=2)


def interval_for(observation):
    if observation.http_status == 429 or (observation.authorized and observation.http_status == 200):
        return timedelta(minutes=5)
    return timedelta(minutes=1)


@dataclass(frozen=True)
class HealthClaim:
    token: UUID
    checked_at: datetime
    provider_id: str
    credential_ref: str


class HealthScheduler:
    def __init__(self, *, session_factory, channel_id: UUID, poll_seconds=15.0):
        if poll_seconds <= 0:
            raise ValueError("Invalid poll interval")
        self.session_factory = session_factory
        self.channel_id = channel_id
        self.poll_seconds = poll_seconds

    @staticmethod
    def eligible(channel):
        return channel is not None and channel.status == "active" and channel.provider == "whapi"

    def _claim(self):
        with self.session_factory.begin() as session:
            # Serialize creation and claiming with the channel row; release before HTTP.
            channel = session.get(WhatsAppChannel, self.channel_id, with_for_update=True)
            if not self.eligible(channel):
                return None
            now = session.scalar(select(func.clock_timestamp()))
            session.execute(insert(ChannelHealthSchedule).values(channel_id=self.channel_id,
                next_check_at=now).on_conflict_do_nothing(index_elements=[ChannelHealthSchedule.channel_id]))
            job = session.get(ChannelHealthSchedule, self.channel_id, with_for_update=True)
            if job.next_check_at > now:
                return None
            job.claim_token = uuid4()
            job.next_check_at = now + LEASE
            return HealthClaim(job.claim_token, now, channel.provider_channel_id, channel.credential_ref)

    def _observe(self, claim):
        try:
            token = EnvironmentCredentialResolver().resolve(claim.credential_ref)
        except CredentialError:
            return HealthObservation(ChannelHealth.UNKNOWN, error_code="credential_unavailable")
        with httpx.Client(trust_env=False, follow_redirects=False) as client:
            return check_whapi_health(client=client, token=token, expected_channel_id=claim.provider_id)

    def _complete(self, claim, observation):
        with self.session_factory.begin() as session:
            channel = session.get(WhatsAppChannel, self.channel_id, with_for_update=True)
            if channel is None:
                return False
            job = session.get(ChannelHealthSchedule, self.channel_id, with_for_update=True)
            if job is None or job.claim_token != claim.token:
                return False
            now = session.scalar(select(func.clock_timestamp()))
            if not self.eligible(channel) or (channel.provider_channel_id, channel.credential_ref) != (claim.provider_id, claim.credential_ref):
                job.claim_token = None
                job.next_check_at = now
                return False
            if job.next_check_at <= now:
                return False
            health = ChannelHealthRepository(session)
            saved = health.record(self.channel_id, observation, checked_at=claim.checked_at)
            interval = interval_for(observation)
            if saved:
                state = health.get(self.channel_id)
                interval = ChannelRecoveryRepository(session).observe(self.channel_id, observation,
                    consecutive_failures=state.consecutive_failures, now=now, default_interval=interval)
            job.claim_token = None
            job.next_check_at = now + interval
            return saved

    def run_once(self):
        claim = self._claim()
        if claim is None:
            return False
        return self._complete(claim, self._observe(claim))

    async def run_forever(self, stop: asyncio.Event):
        while not stop.is_set():
            try:
                await asyncio.to_thread(self.run_once)
            except Exception:
                logger.error("Channel health scheduler cycle failed")
            if not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.poll_seconds)
                except TimeoutError:
                    pass
