from dataclasses import dataclass
from typing import Protocol
from uuid import UUID
from datetime import datetime
from typing import Literal

@dataclass(frozen=True)
class ChannelConfig:

    id: UUID
    provider: str
    provider_channel_id: str
    credential_ref: str
    status: str


@dataclass(frozen=True)
class WhatsAppRecipient:

    identifier_type: str
    identifier_value: str


@dataclass(frozen=True)
class MessageOption:

    id: str
    title: str
    description: str | None = None


@dataclass(frozen=True)
class SendResult:

    channel_id: UUID
    message_id: str
    provider_status: str | None

    @property
    def delivered(self) -> bool:

        return self.provider_status in {
            "delivered",
            "read",
            "played"
        }


class WhatsAppProvider(Protocol):

    async def send_text(
        self,
        recipient: WhatsAppRecipient,
        text: str
    ) -> SendResult:
        ...

    async def send_buttons(
        self,
        recipient: WhatsAppRecipient,
        text: str,
        options: list[MessageOption]
    ) -> SendResult:
        ...

    async def send_list(
        self,
        recipient: WhatsAppRecipient,
        text: str,
        options: list[MessageOption],
        button_label: str = "Odaberi",
        section_title: str = "Dostupne opcije"
    ) -> SendResult:
        ...
        
@dataclass(frozen=True)
class IncomingMessage:

        channel_id: UUID
        provider_message_id: str

        sender: WhatsAppRecipient

        message_type: Literal[
            "text",
            "button_reply",
            "list_reply"
        ]

        timestamp: datetime

        text: str | None = None
        selected_option_id: str | None = None
        selected_option_title: str | None = None

        sender_name: str | None = None
        quoted_message_id: str | None = None

        @property
        def is_interactive_reply(self) -> bool:

            return self.message_type in {
                "button_reply",
                "list_reply"
            }


@dataclass(frozen=True)
class ParsedWebhook:

        provider_channel_id: str

        messages: tuple[IncomingMessage, ...]

        ignored_count: int = 0