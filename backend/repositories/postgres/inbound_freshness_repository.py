"""Serialize the inbound freshness decision per channel and sender.

Caller owns the transaction, including deduplication and business handling.
No message content, provider calls or independent commits.
"""
import json
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from core.inbound_freshness_policy import freshness_reason
from models.inbound_message_watermark import InboundMessageWatermark
from models.processed_webhook_message import ProcessedWebhookMessage


class InboundFreshnessRepository:
    def __init__(self, session):
        self.session = session

    def check(self, message, *, clock=None):
        row = InboundMessageWatermark
        key = (message.channel_id, message.sender.identifier_type, message.sender.identifier_value)
        # Stable, unambiguous lock key. Hash collisions only serialize unrelated senders.
        lock_key = "reservix:inbound:" + json.dumps([str(key[0]), key[1], key[2]], ensure_ascii=True)
        self.session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))
        now = clock() if clock is not None else self.session.scalar(select(func.clock_timestamp()))
        reason = freshness_reason(message.timestamp, now)
        if reason is not None:
            return reason
        stmt = insert(row).values(channel_id=key[0], sender_type=key[1], sender_value=key[2],
                                  last_message_at=message.timestamp)
        # Equal seconds are allowed: WhatsApp timestamps may have second precision.
        stmt = stmt.on_conflict_do_update(index_elements=[row.channel_id, row.sender_type, row.sender_value],
            set_={"last_message_at": stmt.excluded.last_message_at},
            where=row.last_message_at <= stmt.excluded.last_message_at)
        if self.session.execute(stmt.returning(row.channel_id)).scalar_one_or_none() is None:
            return "out_of_order"
        return None

    def mark_ignored(self, message, reason):
        row = ProcessedWebhookMessage
        self.session.execute(update(row).where(row.channel_id == message.channel_id,
            row.provider_message_id == message.provider_message_id).values(disposition=reason))
