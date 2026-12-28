"""Conservative retention and scheduling policy, using the database clock."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from core.rate_limit_policy import minute_window

SESSION_GRACE = timedelta(hours=24)
BUCKET_RETENTION_MINUTES = 24 * 60
BATCH_SIZE = 250
NORMAL_INTERVAL = timedelta(minutes=15)
BACKLOG_INTERVAL = timedelta(minutes=1)


def cutoffs(now: datetime):
    window, _ = minute_window(now)
    return now - SESSION_GRACE, window - BUCKET_RETENTION_MINUTES


def validate_batch(limit):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Maintenance batch must be 1..1000")


@dataclass(frozen=True)
class MaintenanceCounts:
    sessions_deleted: int = 0
    buckets_deleted: int = 0
    messages_expired: int = 0
    auth_sessions_deleted: int = 0
    password_setups_deleted: int = 0

    def interval(self, limit: int) -> timedelta:
        validate_batch(limit)
        if max(self.sessions_deleted, self.buckets_deleted, self.messages_expired,
               self.auth_sessions_deleted, self.password_setups_deleted) >= limit:
            return BACKLOG_INTERVAL
        return NORMAL_INTERVAL
