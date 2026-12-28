"""Periodic, explicitly channel-scoped reminder production; no network I/O."""
import asyncio
import logging
import math
from uuid import UUID

from sqlalchemy import text

logger = logging.getLogger(__name__)


def try_channel_lock(session, channel_id: UUID) -> bool:
    # Transaction-scoped and nonblocking. Queue's appointment locks and ledger
    # remain the authoritative duplicate barrier, even without this lock.
    return bool(session.scalar(text(
        "SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"
    ), {"key": f"reservix:reminder-scheduler:{channel_id}"}))


class ReminderScheduler:
    def __init__(self, *, session_factory, channel_id: UUID,
                 poll_seconds: float = 60.0, batch_size: int = 100):
        if not isinstance(channel_id, UUID):
            raise ValueError("Explicit reminder channel UUID required")
        if (not math.isfinite(poll_seconds) or poll_seconds <= 0
                or type(batch_size) is not int or not 1 <= batch_size <= 500):
            raise ValueError("Invalid reminder scheduler configuration")
        self.session_factory = session_factory
        self.channel_id = channel_id
        self.poll_seconds = poll_seconds
        self.batch_size = batch_size
        self._run_lock = asyncio.Lock()

    def validate_startup(self) -> None:
        """Current runtime is a single-channel local sandbox, not production."""
        from repositories.postgres import ChannelRepository
        with self.session_factory.begin() as session:
            if session.scalar(text("SELECT current_database()")) != "reservix_dev":
                raise RuntimeError("Reminder scheduler is restricted to reservix_dev")
            session.execute(text("SELECT 1 FROM salon_reminder_settings LIMIT 1"))
            session.execute(text("SELECT 1 FROM appointment_reminders LIMIT 1"))
            repo = ChannelRepository(session)
            channel = repo.get_by_id(self.channel_id)
            if (channel is None or channel.status != "active"
                    or channel.channel_type != "dedicated"
                    or len(repo.get_active_salons(self.channel_id)) != 1):
                raise RuntimeError("Reminder scheduler requires an active Pro channel with one active salon")

    def _enqueue(self, session) -> list[int]:
        from services.postgres.messaging.reminder_queue import ReminderQueue
        return ReminderQueue(session).enqueue_due(
            channel_id=self.channel_id, limit=self.batch_size)

    def _tick(self) -> int:
        with self.session_factory.begin() as session:
            # Bound individual DB statements and lock waits, not total batch time.
            session.execute(text("SET LOCAL statement_timeout = '15s'"))
            session.execute(text("SET LOCAL lock_timeout = '3s'"))
            if not try_channel_lock(session, self.channel_id):
                return 0
            count = len(self._enqueue(session))
        return count  # Only report work after successful commit.

    async def run_once(self) -> int:
        async with self._run_lock:
            return await asyncio.to_thread(self._tick)

    async def run_forever(self, stop: asyncio.Event) -> None:
        """Immediately check once, then poll; graceful stop waits for the tick."""
        while not stop.is_set():
            try:
                count = await self.run_once()
                if count:
                    logger.info("Reminder scheduler enqueued %s message(s)", count)
            except Exception:
                # Do not log payload, phone number, token or DB error details.
                logger.error("Reminder scheduler tick failed; retrying on next poll")
            if not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.poll_seconds)
                except TimeoutError:
                    pass
