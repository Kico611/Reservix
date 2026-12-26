import re
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models.outbound_message import OutboundMessage
from core.outbox_expiration_policy import expiry_deadline


class OutboxRepository:
    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _identifier(value: str) -> str:
        if (
            not isinstance(value, str)
            or not 1 <= len(value) <= 255
            or not value.isprintable()
            or any(character.isspace() for character in value)
        ):
            raise ValueError("Invalid message or recipient identifier")
        return value

    def enqueue(
        self,
        *,
        channel_id: UUID,
        inbound_message_id: str,
        recipient_type: str,
        recipient_value: str,
        text: str,
        options: list[dict] | None = None,
        allow_numeric_selection: bool = True,
        short_lived: bool = False,
        expires_at: datetime | None = None,
    ) -> OutboundMessage:
        inbound_message_id = self._identifier(inbound_message_id)
        recipient_value = self._identifier(recipient_value)

        if recipient_type not in {"phone", "lid", "bsuid"}:
            raise ValueError("Invalid recipient type")
        if recipient_type == "phone" and not re.fullmatch(r"\+[1-9][0-9]{1,14}", recipient_value):
            raise ValueError("Invalid phone recipient")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Outbound message text is required")
        if type(allow_numeric_selection) is not bool:
            raise ValueError("Invalid numeric selection flag")

        options = [] if options is None else options
        if not isinstance(options, list) or len(options) > 10:
            raise ValueError("Invalid menu options")

        normalized_options = []
        seen_ids = set()
        for option in options:
            if not isinstance(option, dict):
                raise ValueError("Invalid menu option")
            option_id = option.get("id")
            title = option.get("title")
            description = option.get("description")
            if not isinstance(option_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", option_id):
                raise ValueError("Invalid option identifier")
            if option_id in seen_ids:
                raise ValueError("Duplicate option identifier")
            if not isinstance(title, str) or not title.strip() or len(title) > 24:
                raise ValueError("Invalid option title")
            if description is not None and (not isinstance(description, str) or len(description) > 72):
                raise ValueError("Invalid option description")
            seen_ids.add(option_id)
            normalized_options.append({
                "id": option_id, "title": title, "description": description,
            })

        if type(short_lived) is not bool:
            raise ValueError("Invalid expiry policy")
        now = self.session.scalar(select(func.clock_timestamp()))
        deadline = expiry_deadline(now, short_lived=short_lived or bool(normalized_options),
                                   explicit=expires_at)
        message = OutboundMessage(
            expires_at=deadline,
            channel_id=channel_id,
            inbound_message_id=inbound_message_id,
            recipient_type=recipient_type,
            recipient_value=recipient_value,
            payload={
                "version": 1,
                "text": text,
                "options": normalized_options,
                "allow_numeric_selection": allow_numeric_selection,
            },
        )
        self.session.add(message)
        # Intentionally no commit. Duplicate source is a transaction error:
        # the WebhookProcessor is responsible for deduplication before handling.
        self.session.flush()
        return message

    def get_by_source(
        self, channel_id: UUID, inbound_message_id: str,
    ) -> OutboundMessage | None:
        return self.session.scalars(
            select(OutboundMessage).where(
                OutboundMessage.channel_id == channel_id,
                OutboundMessage.inbound_message_id == inbound_message_id,
            )
        ).one_or_none()
