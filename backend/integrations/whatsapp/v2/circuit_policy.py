"""Conservative channel-level pause policy; never authorizes a resend."""
from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True)
class CircuitPause:
    duration: timedelta | None  # None = manual hold, not an automatic retry.


_MANUAL = {"http_401", "http_403", "CredentialError", "UnsupportedProviderError",
           "credential_unavailable", "lookup_http_401", "lookup_http_403"}
_RATE = {"http_429", "lookup_http_429"}
_TRANSIENT = {"delivery_unknown", "invalid_send_result", "lookup_network_error"}


def pause_for_error(code: str) -> CircuitPause | None:
    if code in _MANUAL:
        return CircuitPause(None)
    if code in _RATE:
        return CircuitPause(timedelta(minutes=15))
    if code in _TRANSIENT or (len(code) == 15 and code.startswith("lookup_http_5") and code[-2:].isdigit()):
        return CircuitPause(timedelta(minutes=1))
    return None
