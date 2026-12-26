"""Read-only provider lookup. Never send or resend a WhatsApp message."""
from urllib.parse import quote

import httpx

from integrations.whatsapp.v2.delivery_status import DeliveryStatus
from integrations.whatsapp.v2.whapi_status_parser import (
    normalize_provider_status, valid_provider_id,
)


class MessageLookupError(Exception):
    """Stable error code; no raw provider response, token or message content."""


class WhapiMessageLookup:
    BASE_URL = "https://gate.whapi.cloud"

    def __init__(self, *, client: httpx.Client, token: str):
        self.client = client
        self.token = token

    def get_status(self, provider_message_id: str) -> DeliveryStatus:
        # Treat the ID as one path segment; do not allow traversal or delimiters.
        if (not valid_provider_id(provider_message_id)
                or provider_message_id in {".", ".."}
                or any(c in provider_message_id for c in "/\\?#%")):
            raise MessageLookupError("invalid_provider_id")
        try:
            response = self.client.get(
                f"{self.BASE_URL}/messages/{quote(provider_message_id, safe='')}",
                headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"},
                timeout=15.0, follow_redirects=False,
            )
        except httpx.RequestError:
            raise MessageLookupError("lookup_network_error") from None
        if not response.is_success:
            raise MessageLookupError(f"lookup_http_{response.status_code}")
        try:
            data = response.json()
        except ValueError:
            raise MessageLookupError("invalid_lookup_response") from None
        if not isinstance(data, dict):
            raise MessageLookupError("invalid_lookup_response")
        message = data.get("message", data)
        if (not isinstance(message, dict) or message.get("id") != provider_message_id
                or message.get("from_me") is not True):
            raise MessageLookupError("lookup_identity_mismatch")
        status = normalize_provider_status(message.get("status"))
        if status is None:
            raise MessageLookupError("unsupported_lookup_status")
        # The message timestamp is not the delivery-status timestamp.
        return status
