"""Pure policy for health-owned holds. Never authorizes provider actions."""
from datetime import timedelta

RECOVERY_CHECK_INTERVAL = timedelta(minutes=1)
RATE_COOLDOWN = timedelta(minutes=15)
ESCALATION_AGE = timedelta(minutes=15)
RECOVERY_SUCCESSES = 2


def failure_policy(observation, consecutive_failures):
    """Return (open_hold, requires_intervention, stable_reason, cooldown)."""
    status = observation.status.value
    http = observation.http_status
    code = observation.error_code
    if code in {"credential_unavailable", "channel_identity_mismatch"}:
        return True, True, code, None
    if http in {401, 403}:
        return True, True, f"health_http_{http}", None
    if http == 429:
        return True, False, "health_http_429", RATE_COOLDOWN
    if status == "QR":
        return True, True, "health_qr", None
    if status in {"STOP", "SYNC_ERROR"}:
        return True, False, "health_" + status.lower(), None
    return consecutive_failures >= 2, False, "health_unavailable", None
