"""Reject ambiguous session credentials instead of choosing first or last."""
from services.auth.session_policy import COOKIE_NAME, token_digest


def session_cookie(headers):
    values = []
    for header in headers:
        for part in header.split(';'):
            key, sep, value = part.strip().partition('=')
            if key.strip() == COOKIE_NAME:
                values.append(value.strip() if sep else None)
    if len(values) != 1 or token_digest(values[0]) is None:
        return None
    return values[0]
