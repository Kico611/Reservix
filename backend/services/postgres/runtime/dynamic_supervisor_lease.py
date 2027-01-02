"""Fail-closed watchdog for the dynamic runtime's PostgreSQL session lock."""
import asyncio
import logging
import time

from sqlalchemy import text

logger = logging.getLogger(__name__)

# The existing positive bigint advisory key occupies two unsigned 32-bit fields.
# objsubid=1 distinguishes bigint locks from the two-int advisory lock namespace.
_LOCK_CHECK = text('''SELECT EXISTS (
    SELECT 1 FROM pg_locks
    WHERE locktype = 'advisory' AND granted AND mode = 'ExclusiveLock'
      AND pid = pg_backend_pid() AND pid = :pid
      AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
      AND classid::bigint = :high AND objid::bigint = :low AND objsubid = 1
)''')


def owns_lock(connection, key, pid):
    # Never permit SQLAlchemy to silently reconnect an invalidated guard.
    if connection.closed or connection.invalidated:
        return False
    owned = connection.scalar(_LOCK_CHECK, {
        'pid': pid, 'high': key >> 32, 'low': key & 0xffffffff,
    })
    connection.commit()
    return owned is True and not connection.invalidated


class SupervisorLease:
    """A successful check grants a short local admission window, not a DB fence.

    Loss or expiry is sticky until a fresh process startup; no re-acquisition.
    Only the event loop updates this state. The SQL check runs in one worker
    thread at a time, and shutdown waits for it before touching the connection.
    """
    def __init__(self, *, clock=time.monotonic, ttl=10.0, interval=2.0):
        if not 0 < interval < ttl:
            raise ValueError('Invalid supervisor lease timing')
        self.clock = clock
        self.ttl = ttl
        self.interval = interval
        self.checked_at = clock()
        self.lost = False

    def valid(self):
        if not self.lost and self.clock() - self.checked_at >= self.ttl:
            self.lost = True
        return not self.lost

    def confirm(self, started_at):
        # A delayed successful result cannot revive an expired lease or grant
        # freshness beyond the start of its own database check.
        if not self.valid() or self.clock() - started_at >= self.ttl:
            self.lost = True
            return False
        self.checked_at = started_at
        return True

    async def watch(self, stop, check):
        try:
            while not stop.is_set():
                if not self.valid():
                    break
                started_at = self.clock()
                try:
                    probe = asyncio.create_task(asyncio.to_thread(check))
                    try:
                        ok = await asyncio.shield(probe)
                    except asyncio.CancelledError:
                        # Do not close the guard while its thread still uses it.
                        await asyncio.gather(probe, return_exceptions=True)
                        raise
                except Exception:
                    ok = False
                if not ok or not self.confirm(started_at):
                    break
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.interval)
                except TimeoutError:
                    pass
        finally:
            # Normal shutdown also closes admission. A watchdog exit of any
            # kind must not leave the dynamic runtime running without checks.
            self.lost = True
            if not stop.is_set():
                logger.error('Dynamic supervisor lock verification lost; restart required')
                stop.set()
