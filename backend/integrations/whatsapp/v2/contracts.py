from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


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