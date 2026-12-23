import json
import unittest

from datetime import datetime, timezone
from uuid import uuid4

from conversations.v2.intents import (
    Intent,
    detect_intent,
)

from conversations.v2.menus import (
    MenuEntry,
    create_menu,
    menu_response,
    resolve_selection,
    paginate,
)

from integrations.whatsapp.v2.contracts import (
    IncomingMessage,
    WhatsAppRecipient,
)


class TestConversationMenusV2(unittest.TestCase):

    def message(
        self,
        text=None,
        option_id=None
    ):

        return IncomingMessage(
            channel_id=uuid4(),
            provider_message_id="test-message",
            sender=WhatsAppRecipient(
                "phone",
                "+38763123456"
            ),
            timestamp=datetime.now(timezone.utc),
            message_type=(
                "button_reply"
                if option_id is not None
                else "text"
            ),
            text=text,
            selected_option_id=option_id
        )

    def entries(self, count):

        return [
            MenuEntry(
                action="select_service",
                title=f"Usluga {index}",
                value=str(index)
            )
            for index in range(1, count + 1)
        ]

    def test_intent_detection(self):

        cases = {
            "OTKAŽI!": Intent.CANCEL,
            "otkazi": Intent.CANCEL,
            "Želim otkazati termin": Intent.CANCEL,
            "Želim termin": Intent.BOOK,
            "Naruči me": Intent.BOOK,
            "Kada mi je termin?": Intent.VIEW,
            "Promijeni salon": Intent.CHANGE_SALON,
            "Dobar dan": Intent.MAIN_MENU,
            "Ne želim otkazati termin": Intent.UNKNOWN,
            "1": Intent.UNKNOWN,
            "": Intent.UNKNOWN,
        }

        for text, expected in cases.items():

            with self.subTest(text=text):

                self.assertEqual(
                    detect_intent(text),
                    expected
                )

    def test_unique_menu_identifiers(self):

        first = create_menu(
            "Odaberite uslugu",
            self.entries(3)
        )

        second = create_menu(
            "Odaberite uslugu",
            self.entries(3)
        )

        first_ids = {
            option["id"]
            for option in first["options"]
        }

        second_ids = {
            option["id"]
            for option in second["options"]
        }

        self.assertEqual(len(first_ids), 3)

        self.assertTrue(
            first_ids.isdisjoint(second_ids)
        )

    def test_interactive_selection(self):

        menu = create_menu(
            "Odaberite uslugu",
            self.entries(3)
        )

        option_id = menu["options"][1]["id"]

        selected = resolve_selection(
            menu,
            self.message(option_id=option_id)
        )

        self.assertEqual(
            selected["value"],
            "2"
        )

    def test_stale_interactive_selection(self):

        first = create_menu(
            "Prvi izbornik",
            self.entries(3)
        )

        second = create_menu(
            "Drugi izbornik",
            self.entries(3)
        )

        old_id = first["options"][0]["id"]

        self.assertIsNone(
            resolve_selection(
                second,
                self.message(option_id=old_id)
            )
        )

    def test_numeric_selection(self):

        menu = create_menu(
            "Odaberite uslugu",
            self.entries(3)
        )

        selected = resolve_selection(
            menu,
            self.message(text=" 2 ")
        )

        self.assertEqual(
            selected["value"],
            "2"
        )

        for text in [
            "0",
            "4",
            "-1",
            "abc",
            "2.5",
            "999999999999"
        ]:

            with self.subTest(text=text):

                self.assertIsNone(
                    resolve_selection(
                        menu,
                        self.message(text=text)
                    )
                )

    def test_menu_pagination(self):

        entries = self.entries(25)

        first, page, count = paginate(
            entries,
            page=0
        )

        self.assertEqual(page, 0)
        self.assertEqual(count, 4)

        self.assertEqual(len(first), 9)

        second, page, count = paginate(
            entries,
            page=1
        )

        self.assertEqual(page, 1)
        self.assertEqual(len(second), 10)

        last, page, count = paginate(
            entries,
            page=999
        )

        self.assertEqual(page, 3)

        self.assertLessEqual(
            len(last),
            10
        )

    def test_menu_json_serialization(self):

        menu = create_menu(
            "Odaberite uslugu",
            [
                MenuEntry(
                    action="select_service",
                    title="Vrlo dugačak naziv usluge šišanja",
                    value="test",
                    description="Opis usluge" * 20
                )
            ]
        )

        restored = json.loads(
            json.dumps(menu)
        )

        response = menu_response(
            restored
        )

        self.assertTrue(response.is_menu)

        self.assertEqual(
            len(response.options),
            1
        )

        option = response.options[0]

        self.assertLessEqual(
            len(option.title),
            24
        )

        self.assertLessEqual(
            len(option.description),
            72
        )

    def test_invalid_menu_size(self):

        for count in [0, 11]:

            with self.assertRaises(ValueError):

                create_menu(
                    "Testni izbornik",
                    self.entries(count)
                )


if __name__ == "__main__":
    unittest.main()