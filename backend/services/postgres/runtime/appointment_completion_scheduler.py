"""Bounded, idempotent automatic appointment completion. No provider calls."""
import asyncio
import logging
from sqlalchemy import text
from core.runtime_reliability import TickProgress

logger = logging.getLogger(__name__)
BATCH_SIZE = 200
POLL_SECONDS = 30


def complete_due_appointments(session, *, now, limit=BATCH_SIZE):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('Timezone-aware cutoff required')
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('Invalid completion batch size')
    # Lock only selected appointment rows. Never acquire employee locks after these.
    # Concurrent workers skip locked rows; manual status updates retain version checks.
    result = session.execute(text("""
        WITH due AS (
            SELECT id FROM appointments
            WHERE status = 'confirmed' AND ends_at <= :now
            ORDER BY ends_at, id
            LIMIT :limit
            FOR UPDATE SKIP LOCKED
        )
        UPDATE appointments AS a
        SET status = 'completed', updated_at = clock_timestamp()
        FROM due WHERE a.id = due.id AND a.status = 'confirmed'
        RETURNING a.id
    """), {'now': now, 'limit': limit})
    return len(result.scalars().all())


class AppointmentCompletionScheduler:
    def __init__(self, *, session_factory):
        self.session_factory = session_factory
        self.progress = TickProgress()

    def validate_startup(self):
        with self.session_factory() as session:
            if session.scalar(text("SELECT to_regclass('ix_appointments_confirmed_end')")) is None:
                raise RuntimeError('Auto-completion migration required')

    def run_once(self):
        with self.session_factory.begin() as session:
            session.execute(text("SET LOCAL statement_timeout = '15s'"))
            session.execute(text("SET LOCAL lock_timeout = '3s'"))
            now = session.scalar(text('SELECT clock_timestamp()'))
            return complete_due_appointments(session, now=now)

    async def run_forever(self, stop):
        while not stop.is_set():
            delay = POLL_SECONDS
            try:
                count = await asyncio.to_thread(self.run_once)
                self.progress.success()
                if count:
                    logger.info('Automatically completed appointments count=%s', count)
                if count == BATCH_SIZE:
                    delay = 1  # Bounded catch-up after downtime, yield between batches.
            except Exception:
                logger.error('Appointment auto-completion failed; retry on next poll', exc_info=False)
            if not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=delay)
                except TimeoutError:
                    pass
