import re
import unicodedata

from enum import Enum


class Intent(str, Enum):

    MAIN_MENU = "main_menu"
    BOOK = "book"
    VIEW = "view"
    CANCEL = "cancel"
    CHANGE_SALON = "change_salon"
    UNKNOWN = "unknown"


def normalize_text(value: str) -> str:

    value = value.casefold().replace("đ", "dj")

    value = unicodedata.normalize(
        "NFKD",
        value
    )

    value = "".join(
        character
        for character in value
        if not unicodedata.combining(character)
    )

    value = re.sub(
        r"[^a-z0-9]+",
        " ",
        value
    )

    return " ".join(value.split())


INTENT_PHRASES = {
    Intent.MAIN_MENU: {
        "izbornik",
        "menu",
        "glavni izbornik",
        "pocetak",
        "pozdrav",
        "bok",
        "cao",
        "zdravo",
        "dobar dan",
        "dobro jutro",
        "dobra vecer",
    },

    Intent.BOOK: {
        "termin",
        "rezerviraj",
        "rezervacija",
        "rezerviraj termin",
        "zelim termin",
        "zelim rezervirati termin",
        "naruci me",
        "trebam termin",
        "zakazi termin",
        "zakazivanje termina",
        "slobodni termini",
    },

    Intent.VIEW: {
        "moji termini",
        "moje rezervacije",
        "pregled rezervacija",
        "pregled termina",
        "kada mi je termin",
        "kad mi je termin",
        "imam li termin",
    },

    Intent.CANCEL: {
        "otkazi",
        "otkazivanje",
        "otkazi termin",
        "otkazi rezervaciju",
        "zelim otkazati termin",
        "zelim otkazati rezervaciju",
        "ponisti termin",
    },

    Intent.CHANGE_SALON: {
        "promijeni salon",
        "promjena salona",
        "drugi salon",
        "odaberi drugi salon",
        "promeni salon",
    },
}


def detect_intent(
    text: str | None
) -> Intent:

    if not text:
        return Intent.UNKNOWN

    normalized = normalize_text(text)

    for intent, phrases in INTENT_PHRASES.items():

        if normalized in phrases:
            return intent

    return Intent.UNKNOWN