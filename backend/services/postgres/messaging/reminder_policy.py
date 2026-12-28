"""Pure reminder eligibility rules; no DB or network side effects."""
from datetime import datetime, timedelta, timezone
from uuid import UUID
from collections.abc import Collection

DEFAULT_LEAD_MINUTES = 1440
MIN_LEAD_MINUTES = 60
MAX_LEAD_MINUTES = 10080
CATCH_UP = timedelta(minutes=15)


def _utc(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise ValueError("Timezone-aware datetime is required")
    return value.astimezone(timezone.utc)


def eligible_due_at(*, enabled: bool, lead_minutes: int,
                    channel_id: UUID, channel_type: str, channel_status: str,
                    active_salon_ids: Collection[UUID], salon_id: UUID,
                    appointment_channel_id: UUID | None, appointment_status: str,
                    booked_at: datetime, starts_at: datetime, now: datetime) -> datetime | None:
    """Return due time in UTC if this booking qualifies now.

    MVP: original active dedicated channel, exactly one active salon, opt-in,
    confirmed future appointment. Do not send late-booking or old reminders.
    Callers must also check tenant/salon scope, ledger and verified recipient,
    and revalidate under transaction before queueing/dispatching.
    """
    if type(lead_minutes) is not int or not MIN_LEAD_MINUTES <= lead_minutes <= MAX_LEAD_MINUTES:
        raise ValueError("Invalid reminder lead time")
    booked_at, starts_at, now = map(_utc, (booked_at, starts_at, now))
    if (not enabled or channel_type != "dedicated" or channel_status != "active"
            or set(active_salon_ids) != {salon_id}
            or appointment_channel_id != channel_id
            or appointment_status != "confirmed" or starts_at <= now
            or booked_at > now):
        return None
    due_at = starts_at - timedelta(minutes=lead_minutes)
    if booked_at > due_at or not due_at <= now <= due_at + CATCH_UP:
        return None
    return due_at
