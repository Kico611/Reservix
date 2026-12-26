import re

import httpx

from integrations.whatsapp.v2.whapi_status_parser import valid_provider_id

from integrations.whatsapp.v2.contracts import (
    WhatsAppRecipient,
    MessageOption,
    SendResult,
    ChannelConfig,
)

from integrations.whatsapp.v2.exceptions import (
    InvalidRecipientError,
    InvalidMessageError,
    MessageRejectedError,
    MessageDeliveryUnknownError,
)


class WhapiProvider:

    BASE_URL = "https://gate.whapi.cloud"

    MAX_BUTTONS = 3
    MAX_LIST_OPTIONS = 10

    def __init__(
        self,
        *,
        channel: ChannelConfig,
        token: str,
        client: httpx.AsyncClient,
        timeout: float = 20.0
    ):

        self.channel = channel
        self._token = token
        self.client = client
        self.timeout = timeout

    @staticmethod
    def _recipient_to_chat_id(
        recipient: WhatsAppRecipient
    ) -> str:

        identifier_type = (
            recipient.identifier_type.strip().lower()
        )

        value = recipient.identifier_value.strip()

        if identifier_type == "phone":

            if not re.fullmatch(
                r"\+[1-9][0-9]{1,14}",
                value
            ):

                raise InvalidRecipientError(
                    "Invalid phone identifier"
                )

            return (
                value.removeprefix("+")
                + "@s.whatsapp.net"
            )

        if identifier_type == "lid":

            if not re.fullmatch(
                r"[0-9]{1,31}@lid",
                value,
                flags=re.IGNORECASE
            ):

                raise InvalidRecipientError(
                    "Invalid LID identifier"
                )

            return value

        raise InvalidRecipientError(
            "Identifier is not supported by Whapi adapter"
        )

    @staticmethod
    def _validate_text(text: str):

        if not isinstance(text, str) or not text.strip():

            raise InvalidMessageError(
                "Message text cannot be empty"
            )

    @staticmethod
    def _validate_options(
        options: list[MessageOption],
        max_options: int,
        max_title_length: int
    ):

        if not 1 <= len(options) <= max_options:

            raise InvalidMessageError(
                "Invalid number of message options"
            )

        used_ids = set()

        for option in options:

            if not re.fullmatch(
                r"[A-Za-z0-9_-]{1,100}",
                option.id
            ):

                raise InvalidMessageError(
                    "Invalid option ID"
                )

            if option.id in used_ids:

                raise InvalidMessageError(
                    "Duplicate option ID"
                )

            if (
                not option.title.strip()
                or len(option.title) > max_title_length
            ):

                raise InvalidMessageError(
                    "Invalid option title"
                )

            if (
                option.description is not None
                and len(option.description) > 72
            ):

                raise InvalidMessageError(
                    "Option description is too long"
                )

            used_ids.add(option.id)

    async def _post(
        self,
        endpoint: str,
        payload: dict
    ) -> SendResult:

        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            "Content-Type": "application/json"
        }

        try:

            response = await self.client.post(
                f"{self.BASE_URL}{endpoint}",
                headers=headers,
                json=payload,
                timeout=self.timeout,
                follow_redirects=False
            )

        except httpx.RequestError:

            raise MessageDeliveryUnknownError(
                "WhatsApp request outcome is unknown"
            ) from None

        if not response.is_success:

            if (
                response.status_code == 408
                or response.status_code >= 500
                or response.is_redirect
            ):

                raise MessageDeliveryUnknownError(
                    "Provider response is inconclusive"
                )

            raise MessageRejectedError(
                response.status_code
            )

        try:

            data = response.json()

        except ValueError:

            raise MessageDeliveryUnknownError(
                "Invalid provider response"
            ) from None

        if not isinstance(data, dict):

            raise MessageDeliveryUnknownError(
                "Unexpected provider response"
            )

        if data.get("sent") is False:

            raise MessageRejectedError(
                response.status_code
            )

        message = data.get("message", data)

        if not isinstance(message, dict):

            raise MessageDeliveryUnknownError(
                "Missing provider message data"
            )

        message_id = message.get("id")
        status = message.get("status")

        if not valid_provider_id(message_id):

            raise MessageDeliveryUnknownError(
                "Missing provider message ID"
            )

        if status == "failed":

            raise MessageRejectedError(
                response.status_code
            )

        if not isinstance(status, str):
            status = None

        return SendResult(
            channel_id=self.channel.id,
            message_id=message_id,
            provider_status=status
        )

    async def send_text(
        self,
        recipient: WhatsAppRecipient,
        text: str
    ) -> SendResult:

        self._validate_text(text)

        payload = {
            "to": self._recipient_to_chat_id(
                recipient
            ),
            "body": text
        }

        return await self._post(
            "/messages/text",
            payload
        )

    async def send_buttons(
        self,
        recipient: WhatsAppRecipient,
        text: str,
        options: list[MessageOption]
    ) -> SendResult:

        self._validate_text(text)

        self._validate_options(
            options,
            max_options=self.MAX_BUTTONS,
            max_title_length=20
        )

        payload = {
            "to": self._recipient_to_chat_id(
                recipient
            ),
            "type": "button",
            "body": {
                "text": text
            },
            "action": {
                "buttons": [
                    {
                        "type": "quick_reply",
                        "id": option.id,
                        "title": option.title
                    }
                    for option in options
                ]
            }
        }

        return await self._post(
            "/messages/interactive",
            payload
        )

    async def send_list(
        self,
        recipient: WhatsAppRecipient,
        text: str,
        options: list[MessageOption],
        button_label: str = "Odaberi",
        section_title: str = "Dostupne opcije"
    ) -> SendResult:

        self._validate_text(text)

        self._validate_options(
            options,
            max_options=self.MAX_LIST_OPTIONS,
            max_title_length=24
        )

        if (
            not button_label.strip()
            or len(button_label) > 20
        ):

            raise InvalidMessageError(
                "Invalid list button label"
            )

        if (
            not section_title.strip()
            or len(section_title) > 24
        ):

            raise InvalidMessageError(
                "Invalid section title"
            )

        rows = []

        for option in options:

            row = {
                "id": option.id,
                "title": option.title
            }

            if option.description is not None:

                row["description"] = (
                    option.description
                )

            rows.append(row)

        payload = {
            "to": self._recipient_to_chat_id(
                recipient
            ),
            "type": "list",
            "body": {
                "text": text
            },
            "action": {
                "list": {
                    "label": button_label,
                    "sections": [
                        {
                            "title": section_title,
                            "rows": rows
                        }
                    ]
                }
            }
        }

        return await self._post(
            "/messages/interactive",
            payload
        )