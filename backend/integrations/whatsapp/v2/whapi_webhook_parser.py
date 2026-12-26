import re

from core.webhook_security import db_safe_text

from datetime import datetime, timezone

from integrations.whatsapp.v2.contracts import (
    ChannelConfig,
    WhatsAppRecipient,
    IncomingMessage,
    ParsedWebhook,
)

from integrations.whatsapp.v2.exceptions import (
    WebhookParseError,
    WebhookChannelMismatchError,
)


class WhapiWebhookParser:

    MAX_TEXT_LENGTH = 16384
    MAX_MESSAGE_ID_LENGTH = 255

    REPLY_TYPES = {
        "buttons_reply": (
            "button_reply",
            "ButtonsV3:"
        ),
        "list_reply": (
            "list_reply",
            "ListV3:"
        )
    }

    @staticmethod
    def _parse_sender(
        chat_id: str
    ) -> WhatsAppRecipient | None:

        if not isinstance(chat_id, str):
            return None

        # Privatni razgovor s LID identitetom
        if re.fullmatch(
            r"[0-9]{1,31}@lid",
            chat_id,
            flags=re.IGNORECASE
        ):

            return WhatsAppRecipient(
                identifier_type="lid",
                identifier_value=(
                    chat_id.split("@")[0] + "@lid"
                )
            )

        # Privatni razgovor s telefonskim brojem
        phone_match = re.fullmatch(
            r"([1-9][0-9]{1,14})"
            r"@(?:s\.whatsapp\.net|c\.us)",
            chat_id,
            flags=re.IGNORECASE
        )

        if phone_match:

            return WhatsAppRecipient(
                identifier_type="phone",
                identifier_value=(
                    "+" + phone_match.group(1)
                )
            )

        # Grupe, newsletteri, statusi i nepoznati chatovi
        return None

    @staticmethod
    def _parse_timestamp(
        value
    ) -> datetime | None:

        if type(value) is not int:
            return None

        if value <= 0:
            return None

        try:

            return datetime.fromtimestamp(
                value,
                tz=timezone.utc
            )

        except (
            ValueError,
            OverflowError,
            OSError
        ):

            return None

    @staticmethod
    def _optional_string(
        value,
        max_length: int
    ) -> str | None:

        if not db_safe_text(value):
            return None

        value = value.strip()

        if not value or len(value) > max_length:
            return None

        return value

    @staticmethod
    def _parse_message_id(
        value
    ) -> str | None:

        if not isinstance(value, str):
            return None

        if (
            not value
            or len(value) > 255
            or any(c.isspace() for c in value)
            or not value.isprintable()
        ):

            return None

        return value

    @staticmethod
    def _normalize_option_id(
        option_id,
        prefix: str
    ) -> str | None:

        if not isinstance(option_id, str):
            return None

        option_id = option_id.removeprefix(
            prefix
        )

        # Isti format ID-a koristimo pri slanju
        # interaktivnih poruka.
        if not re.fullmatch(
            r"[A-Za-z0-9_-]{1,100}",
            option_id
        ):

            return None

        return option_id

    def _parse_message(
        self,
        raw_message,
        channel: ChannelConfig
    ) -> IncomingMessage | None:

        if not isinstance(raw_message, dict):
            return None

        # Obradjujemo samo dolazne poruke.
        # Nedostajuci from_me takodjer odbijamo.
        if raw_message.get("from_me") is not False:
            return None

        message_id = self._parse_message_id(
            raw_message.get("id")
        )

        if message_id is None:
            return None

        sender = self._parse_sender(
            raw_message.get("chat_id")
        )

        if sender is None:
            return None

        timestamp = self._parse_timestamp(
            raw_message.get("timestamp")
        )

        if timestamp is None:
            return None

        sender_name = self._optional_string(
            raw_message.get("from_name"),
            max_length=150
        )

        context = raw_message.get("context")

        if not isinstance(context, dict):
            context = {}

        quoted_message_id = self._parse_message_id(
            context.get("quoted_id")
        )

        common_fields = {
            "channel_id": channel.id,
            "provider_message_id": message_id,
            "sender": sender,
            "timestamp": timestamp,
            "sender_name": sender_name,
            "quoted_message_id": quoted_message_id
        }

        message_type = raw_message.get("type")

        # Obicna tekstualna poruka ili tekst s linkom
        if message_type in ("text", "link_preview"):

            content = raw_message.get(
                message_type
            )

            if not isinstance(content, dict):
                return None

            body = self._optional_string(
                content.get("body"),
                max_length=self.MAX_TEXT_LENGTH
            )

            if body is None:
                return None

            return IncomingMessage(
                **common_fields,
                message_type="text",
                text=body
            )

        # Odgovori na interaktivne poruke
        if message_type == "reply":

            reply = raw_message.get("reply")

            if not isinstance(reply, dict):
                return None

            reply_type = reply.get("type")

            if not isinstance(reply_type, str):
                return None

            configuration = self.REPLY_TYPES.get(
                reply_type
            )

            if configuration is None:
                return None

            normalized_type, prefix = configuration

            selected = reply.get(reply_type)

            if not isinstance(selected, dict):
                return None

            option_id = self._normalize_option_id(
                selected.get("id"),
                prefix
            )

            if option_id is None:
                return None

            option_title = self._optional_string(
                selected.get("title"),
                max_length=255
            )

            return IncomingMessage(
                **common_fields,
                message_type=normalized_type,
                selected_option_id=option_id,
                selected_option_title=option_title
            )

        # Slike, video, audio, reakcije i ostalo
        return None

    def parse(
        self,
        payload: dict,
        *,
        channel: ChannelConfig
    ) -> ParsedWebhook:

        if not isinstance(payload, dict):

            raise WebhookParseError(
                "Webhook payload must be an object"
            )

        if channel.provider.strip().lower() != "whapi":

            raise WebhookParseError(
                "Invalid provider for Whapi parser"
            )

        provider_channel_id = payload.get(
            "channel_id"
        )

        if (
            not isinstance(provider_channel_id, str)
            or not provider_channel_id.strip()
        ):

            raise WebhookParseError(
                "Missing provider channel ID"
            )

        # Usporedba s kanalom prethodno
        # pronadjenim u PostgreSQL bazi
        if (
            provider_channel_id
            != channel.provider_channel_id
        ):

            raise WebhookChannelMismatchError(
                "Webhook channel does not match configuration"
            )

        event = payload.get("event")

        if not isinstance(event, dict):

            raise WebhookParseError(
                "Missing webhook event"
            )

        event_type = event.get("type")
        event_action = event.get("event")

        if (
            not isinstance(event_type, str)
            or not isinstance(event_action, str)
        ):

            raise WebhookParseError(
                "Invalid webhook event"
            )

        # Ne obradjujemo statuse isporuke,
        # izmjene poruka i ostale dogadjaje.
        if (
            event_type != "messages"
            or event_action != "post"
        ):

            return ParsedWebhook(
                provider_channel_id=provider_channel_id,
                messages=()
            )

        raw_messages = payload.get("messages")

        if not isinstance(raw_messages, list):

            raise WebhookParseError(
                "Messages must be an array"
            )

        messages = []
        ignored_count = 0
        seen_message_ids = set()

        for raw_message in raw_messages:

            message = self._parse_message(
                raw_message,
                channel
            )

            if message is None:

                ignored_count += 1
                continue

            # Sprjecavanje duplikata unutar
            # istog webhook zahtjeva
            if (
                message.provider_message_id
                in seen_message_ids
            ):

                ignored_count += 1
                continue

            seen_message_ids.add(
                message.provider_message_id
            )

            messages.append(message)

        return ParsedWebhook(
            provider_channel_id=provider_channel_id,
            messages=tuple(messages),
            ignored_count=ignored_count
        )