"""Durable global maintenance: one short transaction, one database-wide lock."""
import asyncio
import logging
import math
from sqlalchemy import func, select, text
from core.maintenance_policy import BATCH_SIZE, validate_batch
from core.runtime_reliability import TickProgress
from core.runtime_environment import is_production, require_runtime_database
from models.database_maintenance_state import DatabaseMaintenanceState
from repositories.postgres.maintenance_repository import MaintenanceRepository

logger = logging.getLogger(__name__)
LOCK_KEY = "reservix:database-maintenance:v1"


def require_local_database(session):
    url = session.get_bind().engine.url
    if (url.get_backend_name() != "postgresql" or url.host not in {"localhost", "127.0.0.1", "::1"}
            or url.database != "reservix_dev"):
        raise RuntimeError("Maintenance requires local PostgreSQL reservix_dev")
    if session.scalar(text("SELECT current_database()")) != "reservix_dev":
        raise RuntimeError("Maintenance requires reservix_dev")


def require_scheduler_database(session):
    if is_production():
        require_runtime_database(session, session.get_bind().engine.url)
    else:
        require_local_database(session)


class MaintenanceScheduler:
    def __init__(self, *, session_factory, poll_seconds=60.0, batch_size=BATCH_SIZE):
        validate_batch(batch_size)
        if not math.isfinite(poll_seconds) or poll_seconds <= 0:
            raise ValueError("Invalid maintenance polling interval")
        self.session_factory = session_factory
        self.progress = TickProgress()
        self.poll_seconds = poll_seconds
        self.batch_size = batch_size

    def validate_startup(self):
        with self.session_factory.begin() as session:
            require_scheduler_database(session)
            if session.get(DatabaseMaintenanceState, 1) is None:
                raise RuntimeError("Database maintenance migration required")

    def run_once(self):
        with self.session_factory.begin() as session:
            require_scheduler_database(session)
            session.execute(text("SET LOCAL statement_timeout = '15s'"))
            session.execute(text("SET LOCAL lock_timeout = '3s'"))
            acquired = session.scalar(select(func.pg_try_advisory_xact_lock(func.hashtextextended(LOCK_KEY, 0))))
            if not acquired:
                return None
            state = session.get(DatabaseMaintenanceState, 1, with_for_update=True)
            if state is None:
                raise RuntimeError("Database maintenance migration required")
            now = session.scalar(select(func.clock_timestamp()))
            if state.next_run_at > now:
                return None
            counts = MaintenanceRepository(session).perform(now=now, limit=self.batch_size)
            finished = session.scalar(select(func.clock_timestamp()))
            state.last_run_at = finished
            state.next_run_at = finished + counts.interval(self.batch_size)
            state.run_count += 1
            state.sessions_deleted = counts.sessions_deleted
            state.buckets_deleted = counts.buckets_deleted
            state.messages_expired = counts.messages_expired
            state.auth_sessions_deleted = counts.auth_sessions_deleted
            state.password_setups_deleted = counts.password_setups_deleted
        return counts  # Work and checkpoint committed together.

    async def run_forever(self, stop: asyncio.Event):
        while not stop.is_set():
            try:
                counts = await asyncio.to_thread(self.run_once)
                self.progress.success()
                if counts is not None:
                    logger.info("Database maintenance completed sessions=%s buckets=%s expired=%s auth_sessions=%s setups=%s",
                                counts.sessions_deleted, counts.buckets_deleted, counts.messages_expired,
                                counts.auth_sessions_deleted, counts.password_setups_deleted)
            except Exception:
                logger.error("Database maintenance failed; transaction rolled back; retry on next poll")
            if not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.poll_seconds)
                except TimeoutError:
                    pass
