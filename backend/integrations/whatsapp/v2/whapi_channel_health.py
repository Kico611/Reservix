"""Read-only Whapi health observation. Never launches or modifies a channel."""
from dataclasses import dataclass
from enum import StrEnum

import httpx


class ChannelHealth(StrEnum):
    AUTH = "AUTH"
    INIT = "INIT"
    LAUNCH = "LAUNCH"
    QR = "QR"
    STOP = "STOP"
    SYNC_ERROR = "SYNC_ERROR"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class HealthObservation:
    status: ChannelHealth
    http_status: int | None = None
    error_code: str | None = None

    @property
    def authorized(self) -> bool:
        return self.status == ChannelHealth.AUTH and self.error_code is None


def parse_health(payload: object, *, expected_channel_id: str) -> HealthObservation:
    """Accept documented status object; never return raw response or secrets."""
    if not isinstance(payload, dict):
        return HealthObservation(ChannelHealth.UNKNOWN, 200, "invalid_health_response")
    # The GET endpoint normally returns a health object. Also accept an envelope.
    health = payload.get("health", payload)
    if not isinstance(health, dict):
        return HealthObservation(ChannelHealth.UNKNOWN, 200, "invalid_health_response")
    for obj in (payload, health):
        if "channel_id" in obj and obj["channel_id"] != expected_channel_id:
            return HealthObservation(ChannelHealth.UNKNOWN, 200, "channel_identity_mismatch")
    raw = health.get("status")
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
        return HealthObservation(ChannelHealth.UNKNOWN, 200, "invalid_health_status")
    try:
        status = ChannelHealth(raw["text"].strip().upper())
    except ValueError:
        status = ChannelHealth.UNKNOWN
    return HealthObservation(status, 200, "unrecognized_health_status" if status == ChannelHealth.UNKNOWN else None)


def check_whapi_health(*, client: httpx.Client, token: str,
                       expected_channel_id: str) -> HealthObservation:
    """An authenticated GET only. One attempt, no retries or redirects."""
    if not isinstance(token, str) or not token or any(c.isspace() for c in token):
        return HealthObservation(ChannelHealth.UNKNOWN, error_code="credential_unavailable")
    try:
        response = client.get(
            "https://gate.whapi.cloud/health",
            params={"wakeup": "false"},
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=10.0, follow_redirects=False,
        )
    except httpx.RequestError:
        return HealthObservation(ChannelHealth.UNKNOWN, error_code="health_network_error")
    if response.status_code != 200:
        return HealthObservation(ChannelHealth.UNKNOWN, response.status_code,
                                 f"health_http_{response.status_code}")
    try:
        payload = response.json()
    except ValueError:
        return HealthObservation(ChannelHealth.UNKNOWN, 200, "invalid_health_response")
    return parse_health(payload, expected_channel_id=expected_channel_id)
