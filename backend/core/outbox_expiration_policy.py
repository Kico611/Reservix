"""Short-lived conversational replies and conservative legacy expiry."""
from datetime import datetime, timedelta

MENU_TTL = timedelta(minutes=5)
REPLY_TTL = timedelta(minutes=10)
LEGACY_TTL = MENU_TTL


def expiry_deadline(now: datetime, *, short_lived: bool, explicit: datetime | None = None) -> datetime:
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Timezone-aware clock required")
    if type(short_lived) is not bool:
        raise ValueError("Invalid expiry policy")
    if explicit is not None:
        if not isinstance(explicit, datetime) or explicit.utcoffset() is None:
            raise ValueError("Timezone-aware expiry required")
        return explicit
    return now + (MENU_TTL if short_lived else REPLY_TTL)
