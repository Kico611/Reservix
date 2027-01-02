"""Production runtime health and bounded DB settings. No I/O at import time."""
from functools import lru_cache
from pathlib import Path
import time

from core.runtime_environment import is_production


def database_engine_options(env=None):
    """Leave development untouched; use bounded libpq waits in production."""
    if not is_production(env):
        return {'pool_timeout': 30}
    return {
        'pool_timeout': 10,
        'pool_recycle': 900,
        'connect_args': {
            'connect_timeout': 5,
            'options': ('-c statement_timeout=30000 -c lock_timeout=5000 '
                        '-c idle_in_transaction_session_timeout=45000'),
            'keepalives': 1,
            'keepalives_idle': 10,
            'keepalives_interval': 5,
            'keepalives_count': 3,
            'tcp_user_timeout': 15000,
        },
    }


@lru_cache(maxsize=1)
def expected_schema_heads():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    config = Config(str(Path(__file__).resolve().parent.parent / 'alembic.ini'))
    heads = tuple(ScriptDirectory.from_config(config).get_heads())
    if len(heads) != 1:
        raise RuntimeError('Expected exactly one Alembic head')
    return heads


def require_current_schema(connection, expected=None):
    from sqlalchemy import text
    heads = expected_schema_heads() if expected is None else tuple(expected)
    actual = tuple(connection.execute(text('SELECT version_num FROM alembic_version')).scalars())
    if len(heads) != 1 or actual != heads:
        raise RuntimeError('Production database migration required')


class TickProgress:
    """Monotonic health of a scheduler loop; initial startup grace included."""
    def __init__(self, *, max_age=180.0, clock=time.monotonic):
        if max_age <= 0:
            raise ValueError('Invalid scheduler progress window')
        self.clock = clock
        self.max_age = max_age
        self.started = clock()
        self.last_success = None

    def success(self):
        self.last_success = self.clock()

    def healthy(self):
        last = self.started if self.last_success is None else self.last_success
        return self.clock() - last < self.max_age


def task_running(task):
    return task is not None and not task.done()


def webhook_worker_ready(state, channel_id):
    """Only production message events need a usable per-channel outbox worker.

    A provider health/circuit finding is not itself a process failure. The
    worker's normal DB fences still decide if a particular claim may send.
    This is an admission snapshot, not an atomic transaction with the worker.
    """
    runtime = getattr(state, 'dynamic_channel_runtime', None)
    if (not getattr(state, 'outbox_enabled', False)
            or not task_running(getattr(state, 'worker_task', None))
            or runtime is None or not runtime.admission_ok()
            or not runtime.scan_fresh()):
        return False
    job = runtime.jobs.get(channel_id)
    channel = runtime.states.get(channel_id, {})
    return bool(job is not None and task_running(job.task) and not job.stop.is_set()
                and channel.get('status') == 'running' and runtime.tick_fresh(channel_id))


def supervisor_scans_fresh(runtime):
    return runtime.scan_fresh() and all(group.scan_fresh() for group in runtime.siblings.values())
