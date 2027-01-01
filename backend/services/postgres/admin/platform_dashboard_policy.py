"""Pure dashboard presentation policy; no provider calls or mutations."""
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

ZONE = ZoneInfo('Europe/Sarajevo')


def day_window(now):
    today = now.astimezone(ZONE).date()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    return days, datetime.combine(days[0], time.min, ZONE), datetime.combine(today + timedelta(days=1), time.min, ZONE)


def fresh(value, now, seconds):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return False
    return isinstance(value, datetime) and value.utcoffset() is not None and 0 <= (now-value).total_seconds() <= seconds


def runtime_status(state, now):
    if not state:
        return 'untracked'
    status = state.get('status')
    if status == 'running':
        return 'running' if fresh(state.get('last_tick_at'), now, 30) else 'stale'
    return status if status in {'waiting','starting','stopping','stopped','inactive','worker_error','discovery_error','invalid_configuration','not_found'} else 'untracked'


def health_status(status, checked_at, now, error_code=None):
    if not fresh(checked_at, now, 600):
        return 'unverified'
    return 'authorized' if status == 'AUTH' and not error_code else 'unhealthy'
