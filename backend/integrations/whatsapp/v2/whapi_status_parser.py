"""Normalize Whapi delivery acknowledgements without touching conversation state."""
from dataclasses import dataclass
from datetime import datetime, timezone

from integrations.whatsapp.v2.delivery_status import DeliveryStatus


@dataclass(frozen=True)
class StatusReceipt:
    provider_message_id: str
    status: DeliveryStatus
    occurred_at: datetime | None = None


def valid_provider_id(value) -> bool:
    return (isinstance(value, str) and 1 <= len(value) <= 255
            and value.isprintable() and not any(c.isspace() for c in value))


def normalize_provider_status(value) -> DeliveryStatus | None:
    if not isinstance(value, str):
        return None
    return {
        "pending": DeliveryStatus.ACCEPTED,
        "sent": DeliveryStatus.SENT,
        "delivered": DeliveryStatus.DELIVERED,
        "read": DeliveryStatus.READ,
        "failed": DeliveryStatus.FAILED,
    }.get(value.strip().lower())


def _timestamp(value) -> datetime | None:
    # Whapi status events document Unix seconds as a string. Accept integers too.
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 11:
        value = int(value)
    if type(value) is not int or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def parse_status_receipts(raw: list) -> tuple[tuple[StatusReceipt, ...], int]:
    """Called only after channel/event/auth validation. Do not persist raw payloads."""
    receipts = []
    ignored = 0
    for item in raw:
        if not isinstance(item, dict):
            ignored += 1
            continue
        provider_id = item.get("id")
        status = normalize_provider_status(item.get("status"))
        recipient = item.get("recipient_id")
        # Exclude explicit story, group, newsletter and broadcast receipts.
        if isinstance(recipient, str) and (recipient == "stories" or recipient.lower().endswith(
                ("@g.us", "@newsletter", "@broadcast"))):
            ignored += 1
            continue
        if not valid_provider_id(provider_id) or status is None:
            ignored += 1
            continue
        receipts.append(StatusReceipt(provider_id, status, _timestamp(item.get("timestamp"))))
    return tuple(receipts), ignored
