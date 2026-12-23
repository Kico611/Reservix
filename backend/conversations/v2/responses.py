from dataclasses import dataclass

from integrations.whatsapp.v2.contracts import (
    MessageOption,
)


@dataclass(frozen=True)
class ConversationResponse:

    text: str

    options: tuple[MessageOption, ...] = ()

    @property
    def is_menu(self) -> bool:

        return bool(self.options)