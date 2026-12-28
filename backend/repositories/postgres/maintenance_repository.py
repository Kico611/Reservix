"""Bounded cleanup. No commits, network calls, or business-record deletion."""
from sqlalchemy import delete, select, tuple_
from core.maintenance_policy import BATCH_SIZE, cutoffs, validate_batch, MaintenanceCounts
from models.conversation_session import ConversationSession
from models.rate_limit_bucket import RateLimitBucket
from repositories.postgres.auth_cleanup_repository import AuthCleanupRepository
from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository


class MaintenanceRepository:
    def __init__(self, session):
        self.session = session

    def delete_sessions(self, *, cutoff, limit=BATCH_SIZE, channel_id=None):
        validate_batch(limit)
        row = ConversationSession
        candidates = select(row.id).where(row.expires_at <= cutoff)
        if channel_id is not None:
            candidates = candidates.where(row.channel_id == channel_id)
        candidates = candidates.order_by(row.expires_at, row.id).limit(limit).with_for_update(skip_locked=True, of=row)
        ids = list(self.session.scalars(candidates))
        if not ids:
            return 0
        stmt = delete(row).where(
            row.id.in_(ids),
            row.expires_at <= cutoff
        )
        return len(self.session.execute(stmt.returning(row.id).execution_options(synchronize_session=False)).scalars().all())

    def delete_buckets(self, *, cutoff_window, limit=BATCH_SIZE, channel_id=None):
        validate_batch(limit)
        row = RateLimitBucket
        candidates = select(row.scope, row.subject).where(row.window_start < cutoff_window)
        if channel_id is not None:
            candidates = candidates.where(row.channel_id == channel_id)
        candidates = candidates.order_by(row.window_start, row.scope, row.subject).limit(limit).with_for_update(skip_locked=True, of=row)
        keys = [tuple(record) for record in self.session.execute(candidates)]
        if not keys:
            return 0

        stmt = delete(row).where(
            tuple_(row.scope, row.subject).in_(keys),
            row.window_start < cutoff_window
        )
        return len(self.session.execute(stmt.returning(row.scope).execution_options(synchronize_session=False)).scalars().all())

    def perform(self, *, now, limit=BATCH_SIZE):
        validate_batch(limit)
        session_cutoff, bucket_cutoff = cutoffs(now)
        # Do not touch deduplication, watermarks, receipts, incidents, reminder
        # ledgers, appointments or unknown/sending/sent/failed outbox rows.
        # Expire pending rows even for a channel with no running worker.
        sessions = self.delete_sessions(cutoff=session_cutoff, limit=limit)
        buckets = self.delete_buckets(cutoff_window=bucket_cutoff, limit=limit)
        messages = OutboxDispatchRepository(self.session).expire_pending(limit=limit)
        auth = AuthCleanupRepository(self.session)
        auth_sessions = auth.delete_sessions(now=now, limit=limit)
        setups = auth.delete_setups(now=now, limit=limit)
        return MaintenanceCounts(sessions, buckets, messages, auth_sessions, setups)
