from dataclasses import dataclass
from uuid import uuid4

from conversations.v2.responses import (
    ConversationResponse,
)

from integrations.whatsapp.v2.contracts import (
    IncomingMessage,
    MessageOption,
)


PAGE_SIZE = 7


@dataclass(frozen=True)
class MenuEntry:

    action: str
    title: str
    value: str | None = None
    description: str | None = None


def shorten(
    value: str,
    limit: int
) -> str:

    if len(value) <= limit:
        return value

    return value[:limit - 1].rstrip() + "…"


def create_menu(
    text: str,
    entries: list[MenuEntry]
) -> dict:

    if not 1 <= len(entries) <= 10:

        raise ValueError(
            "Menu must contain 1 to 10 entries"
        )

    menu_token = uuid4().hex

    options = []

    for index, entry in enumerate(
        entries,
        start=1
    ):

        full_title = entry.title.strip()

        if not full_title:

            raise ValueError(
                "Menu title cannot be empty"
            )

        description = entry.description

        if len(full_title) > 24:

            description = " | ".join(
                value
                for value in (
                    full_title,
                    description
                )
                if value
            )

        options.append({
            "id": f"{menu_token}_{index}",
            "action": entry.action,
            "value": entry.value,
            "title": shorten(full_title, 24),
            "description": (
                shorten(description, 72)
                if description
                else None
            )
        })

    return {
        "text": text,
        "options": options
    }


def menu_response(
    menu: dict
) -> ConversationResponse:

    return ConversationResponse(
        text=menu["text"],
        options=tuple(
            MessageOption(
                id=option["id"],
                title=option["title"],
                description=option["description"]
            )
            for option in menu["options"]
        )
    )


def resolve_selection(
    menu: dict,
    message: IncomingMessage
) -> dict | None:

    options = menu.get("options", [])

    # Interaktivni odgovor mora odgovarati
    # aktualnom izborniku.
    if message.is_interactive_reply:

        return next(
            (
                option
                for option in options
                if option["id"]
                == message.selected_option_id
            ),
            None
        )

    # Tekstualni fallback: korisnik upisuje broj.
    text = (message.text or "").strip()

    if text.casefold() == "natrag":
        return next(
            (option for option in options if option["action"] == "back"),
            None
        )

    if not text.isascii() or not text.isdecimal():
        return None

    if not 1 <= len(text) <= 2:
        return None

    index = int(text) - 1

    if not 0 <= index < len(options):
        return None

    return options[index]


def paginate(
    entries: list[MenuEntry],
    page: int = 0,
    include_back: bool = True
) -> tuple[list[MenuEntry], int, int]:

    page_count = max(
        1,
        (len(entries) + PAGE_SIZE - 1)
        // PAGE_SIZE
    )

    page = max(
        0,
        min(page, page_count - 1)
    )

    start = page * PAGE_SIZE

    options = list(
        entries[start:start + PAGE_SIZE]
    )

    if page > 0:

        options.append(
            MenuEntry(
                action="page",
                title="Prethodna stranica",
                value=str(page - 1)
            )
        )

    if page < page_count - 1:

        options.append(
            MenuEntry(
                action="page",
                title="Sljedeća stranica",
                value=str(page + 1)
            )
        )

    if include_back:

        options.append(
            MenuEntry(
                action="back",
                title="Natrag"
            )
        )

    return options, page, page_count