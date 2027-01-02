"""Read-only observation of business state; writes only monitoring tables."""
import asyncio
import logging
import math
from uuid import UUID
from sqlalchemy import func, select, text
from models.operational_alert import OperationalMonitorState
from core.runtime_reliability import TickProgress
from repositories.postgres.monitoring_repository import MonitoringRepository
from services.postgres.runtime.maintenance_scheduler import require_scheduler_database

logger = logging.getLogger(__name__)
LOCK_KEY = 'reservix:operational-monitor:v1'


class MonitoringScheduler:
    def __init__(self, *, session_factory, channel_ids=(), health=False, outbox=False,
                 maintenance=False, poll_seconds=60.0):
        ids = tuple(channel_ids)
        if len(ids) > 100 or len(set(ids)) != len(ids) or any(not isinstance(i, UUID) for i in ids):
            raise ValueError('Invalid monitoring channel scope')
        if not math.isfinite(poll_seconds) or poll_seconds <= 0:
            raise ValueError('Invalid monitoring polling interval')
        self.session_factory = session_factory
        self.progress = TickProgress()
        self.channel_ids = ids
        self.health = health
        self.outbox = outbox
        self.maintenance = maintenance
        self.poll_seconds = poll_seconds

    def validate_startup(self):
        with self.session_factory.begin() as session:
            require_scheduler_database(session)
            if session.get(OperationalMonitorState, 1) is None:
                raise RuntimeError('Monitoring migration required')
            session.execute(text('SELECT 1 FROM operational_alerts LIMIT 1'))

    def run_once(self):
        with self.session_factory.begin() as session:
            require_scheduler_database(session)
            session.execute(text("SET LOCAL statement_timeout = '15s'"))
            session.execute(text("SET LOCAL lock_timeout = '3s'"))
            if not session.scalar(select(func.pg_try_advisory_xact_lock(func.hashtextextended(LOCK_KEY, 0)))):
                return False
            state = session.get(OperationalMonitorState, 1, with_for_update=True)
            if state is None:
                raise RuntimeError('Monitoring migration required')
            now = session.scalar(select(func.clock_timestamp()))
            MonitoringRepository(session).observe(channel_ids=self.channel_ids, health=self.health,
                outbox=self.outbox, maintenance=self.maintenance, now=now)
            state.last_run_at = session.scalar(select(func.clock_timestamp()))
            state.run_count += 1
        return True

    async def run_forever(self, stop: asyncio.Event):
        while not stop.is_set():
            try:
                if await asyncio.to_thread(self.run_once):
                    self.progress.success()
            except Exception:
                # Database outages cannot be persisted in the unavailable database.
                logger.error('Operational monitoring tick failed; retry on next poll')
            if not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.poll_seconds)
                except TimeoutError:
                    pass
