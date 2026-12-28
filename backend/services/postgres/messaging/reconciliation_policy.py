"""Conservative limits for automatic GET requests (not send retries)."""
from datetime import timedelta

MIN_AGE = timedelta(minutes=2)
MAX_AGE = timedelta(hours=24)
CHANNEL_INTERVAL = timedelta(seconds=60)
RETRY_DELAYS = (timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2))
MAX_ATTEMPTS = len(RETRY_DELAYS)
TERMINAL = ('delivered', 'read', 'failed')


def next_check(now, attempts):
    if not 1 <= attempts <= MAX_ATTEMPTS:
        raise ValueError('Invalid lookup attempt')
    return now + RETRY_DELAYS[attempts - 1]


def channel_pause(error_code):
    if error_code in {'lookup_http_429', 'lookup_http_401', 'lookup_http_403', 'credential_unavailable'}:
        return timedelta(minutes=15)
    if error_code == 'lookup_network_error' or (error_code.startswith('lookup_http_5') and len(error_code) == 15):
        return timedelta(minutes=5)
    return None
