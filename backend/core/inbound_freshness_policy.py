"""Pure timestamp policy. Provider timestamps are never used as the server clock."""
from datetime import datetime, timedelta, timezone

MAX_AGE = timedelta(minutes=5)
MAX_FUTURE_SKEW = timedelta(seconds=30)


def freshness_reason(timestamp: datetime, now: datetime) -> str | None:
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Timezone-aware server clock required")
    if not isinstance(timestamp, datetime) or timestamp.utcoffset() is None:
        return "invalid_timestamp"
    timestamp = timestamp.astimezone(timezone.utc)
    now = now.astimezone(timezone.utc)
    if timestamp <= now - MAX_AGE:
        return "stale"
    if timestamp > now + MAX_FUTURE_SKEW:
        return "future_timestamp"
    return None
