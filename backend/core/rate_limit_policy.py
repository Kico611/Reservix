"""Internal fixed UTC-minute budgets, not advertised provider quotas."""
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

INBOUND_SENDER_LIMIT = 30
INBOUND_CHANNEL_LIMIT = 300
OUTBOUND_CHANNEL_LIMIT = 60
OUTBOUND_PROVIDER_LIMIT = 600

@dataclass(frozen=True)
class Quota:
    scope: str
    subject: str
    limit: int
    channel_id: UUID | None = None

class InboundRateLimited(Exception):
    def __init__(self, retry_after: int):
        super().__init__("Inbound channel rate limited")
        self.retry_after = retry_after

def minute_window(now: datetime) -> tuple[int, int]:
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware database clock required")
    seconds = now.timestamp()
    window = math.floor(seconds / 60)
    return window, max(1, math.ceil((window + 1) * 60 - seconds))

def sender_quota(channel_id, sender_type, sender_value):
    # Avoid duplicating raw recipient identifiers in the quota table.
    digest = hashlib.sha256(json.dumps([sender_type, sender_value],
        ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()
    return Quota("inbound_sender", f"{channel_id}:{digest}", INBOUND_SENDER_LIMIT, channel_id)

def inbound_channel_quota(channel_id):
    return Quota("inbound_channel", str(channel_id), INBOUND_CHANNEL_LIMIT, channel_id)

def outbound_quotas(channel_id, provider):
    return (Quota("outbound_channel", str(channel_id), OUTBOUND_CHANNEL_LIMIT, channel_id),
            Quota("outbound_provider", provider.strip().lower(), OUTBOUND_PROVIDER_LIMIT))
