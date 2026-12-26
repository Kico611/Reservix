"""Atomic shared PostgreSQL budgets. No sleep, HTTP or independent commit."""
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from core.rate_limit_policy import minute_window
from models.rate_limit_bucket import RateLimitBucket

class RateLimitRepository:
    def __init__(self, session):
        self.session = session

    def consume(self, quotas, *, cost=1) -> int:
        """Return 0 on admission, otherwise seconds to retry. All or none.

        The caller must commit admission before a provider request. A
        committed reservation is intentionally not refunded after HTTP errors.
        """
        quotas = sorted(quotas, key=lambda q: (q.scope, q.subject))
        if (type(cost) is not int or cost < 1 or not quotas
                or len({(q.scope, q.subject) for q in quotas}) != len(quotas)
                or any(type(q.limit) is not int or not 1 <= cost <= q.limit <= 1000000 for q in quotas)):
            raise ValueError("Invalid rate limit request")
        now = self.session.scalar(select(func.clock_timestamp()))
        window, delay = minute_window(now)
        row = RateLimitBucket
        # Stable ordering avoids opposite lock acquisition across workers.
        with self.session.begin_nested() as savepoint:
            for quota in quotas:
                stmt = insert(row).values(scope=quota.scope, subject=quota.subject,
                    channel_id=quota.channel_id, window_start=window, used=cost)
                stmt = stmt.on_conflict_do_update(index_elements=[row.scope, row.subject],
                    set_={"window_start": window,
                          "used": case((row.window_start < window, cost), else_=row.used + cost)},
                    where=or_(row.window_start < window,
                              and_(row.window_start == window, row.used <= quota.limit - cost)))
                if self.session.execute(stmt.returning(row.used)).scalar_one_or_none() is None:
                    # A failed provider quota must not consume the channel quota.
                    savepoint.rollback()
                    return delay
        return 0
