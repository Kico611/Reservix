import unittest

from datetime import datetime, timezone
from uuid import uuid4

from integrations.whatsapp.v2 import (
    ChannelConfig,
    WhatsAppRecipient,
    WhapiWebhookParser,
)

from integrations.whatsapp.v2.exceptions import (
    WebhookParseError,
    WebhookChannelMismatchError,
)


class TestWhapiWebhookParser(unittest.TestCase):

    def setUp(self):

        self.parser = WhapiWebhookParser()

        self.channel = ChannelConfig(
            id=uuid4(),
            provider="whapi",
            provider_channel_id="SANDBOX-TEST",
            credential_ref=(
                "env:RESERVIX_WHATSAPP_SANDBOX"
            ),
            status="active"
        )

    def message(self, **overrides):

        message = {
            "id": "message-001",
            "from_me": False,
            "type": "text",
            "chat_id": (
                "38763123456@s.whatsapp.net"
            ),
            "timestamp": 1800000000,
            "from": "38763123456",
            "from_name": "Ivan Maric",
            "text": {
                "body": "Zelim termin sutra"
            }
        }

        message.update(overrides)

        return message

    def payload(self, *messages):

        return {
            "messages": list(messages),
            "event": {
                "type": "messages",
                "event": "post"
            },
            "channel_id": (
                self.channel.provider_channel_id
            )
        }

    def parse(self, *messages):

        return self.parser.parse(
            self.payload(*messages),
            channel=self.channel
        )

    def test_parse_text_message(self):

        result = self.parse(
            self.message()
        )

        self.assertEqual(
            len(result.messages),
            1
        )

        self.assertEqual(
            result.ignored_count,
            0
        )

        message = result.messages[0]

        self.assertEqual(
            message.channel_id,
            self.channel.id
        )

        self.assertEqual(
            message.provider_message_id,
            "message-001"
        )

        self.assertEqual(
            message.message_type,
            "text"
        )

        self.assertEqual(
            message.text,
            "Zelim termin sutra"
        )

        self.assertEqual(
            message.sender,
            WhatsAppRecipient(
                "phone",
                "+38763123456"
            )
        )

        self.assertEqual(
            message.sender_name,
            "Ivan Maric"
        )

        self.assertEqual(
            message.timestamp,
            datetime.fromtimestamp(
                1800000000,
                tz=timezone.utc
            )
        )

        self.assertFalse(
            message.is_interactive_reply
        )

    def test_parse_lid_message(self):

        result = self.parse(
            self.message(
                chat_id="12345678901234@lid",
                **{
                    "from": "12345678901234@lid"
                }
            )
        )

        self.assertEqual(
            result.messages[0].sender,
            WhatsAppRecipient(
                "lid",
                "12345678901234@lid"
            )
        )

    def test_parse_button_reply(self):

        result = self.parse(
            self.message(
                type="reply",
                reply={
                    "type": "buttons_reply",
                    "buttons_reply": {
                        "id": (
                            "ButtonsV3:confirm_booking"
                        ),
                        "title": "Potvrdi"
                    }
                },
                context={
                    "quoted_id": "original-message"
                }
            )
        )

        message = result.messages[0]

        self.assertEqual(
            message.message_type,
            "button_reply"
        )

        self.assertEqual(
            message.selected_option_id,
            "confirm_booking"
        )

        self.assertEqual(
            message.selected_option_title,
            "Potvrdi"
        )

        self.assertEqual(
            message.quoted_message_id,
            "original-message"
        )

        self.assertTrue(
            message.is_interactive_reply
        )

        self.assertIsNone(message.text)

    def test_parse_list_reply(self):

        result = self.parse(
            self.message(
                type="reply",
                reply={
                    "type": "list_reply",
                    "list_reply": {
                        "id": "ListV3:slot_123",
                        "title": "09:30"
                    }
                }
            )
        )

        message = result.messages[0]

        self.assertEqual(
            message.message_type,
            "list_reply"
        )

        self.assertEqual(
            message.selected_option_id,
            "slot_123"
        )

        self.assertEqual(
            message.selected_option_title,
            "09:30"
        )

    def test_reply_without_prefix(self):

        result = self.parse(
            self.message(
                type="reply",
                reply={
                    "type": "buttons_reply",
                    "buttons_reply": {
                        "id": "cancel_booking",
                        "title": "Odustani"
                    }
                }
            )
        )

        self.assertEqual(
            result.messages[0].selected_option_id,
            "cancel_booking"
        )

    def test_ignore_own_messages(self):

        result = self.parse(
            self.message(from_me=True)
        )

        self.assertEqual(
            result.messages,
            ()
        )

        self.assertEqual(
            result.ignored_count,
            1
        )

    def test_ignore_non_private_chats(self):

        chat_ids = [
            "120363000000000000@g.us",
            "status@broadcast",
            "120363000000000000@newsletter",
            "invalid-chat"
        ]

        messages = [
            self.message(
                id=f"message-{index}",
                chat_id=chat_id
            )
            for index, chat_id in enumerate(chat_ids)
        ]

        result = self.parse(*messages)

        self.assertEqual(
            result.messages,
            ()
        )

        self.assertEqual(
            result.ignored_count,
            4
        )

    def test_parse_multiple_messages(self):

        result = self.parse(
            self.message(
                id="message-1"
            ),
            self.message(
                id="message-2",
                text={"body": "Sisanje"}
            ),
            self.message(
                id="message-3",
                from_me=True
            )
        )

        self.assertEqual(
            [
                message.provider_message_id
                for message in result.messages
            ],
            ["message-1", "message-2"]
        )

        self.assertEqual(
            result.ignored_count,
            1
        )

    def test_ignore_duplicate_messages_in_batch(self):

        message = self.message()

        result = self.parse(
            message,
            message,
            message
        )

        self.assertEqual(
            len(result.messages),
            1
        )

        self.assertEqual(
            result.ignored_count,
            2
        )

    def test_invalid_message_data(self):

        missing_from_me = self.message()
        missing_from_me.pop("from_me")

        messages = [
            None,
            [],
            self.message(id=""),
            self.message(timestamp=-1),
            self.message(timestamp=True),
            self.message(timestamp="invalid"),
            self.message(text={"body": "   "}),
            self.message(text=None),
            self.message(type="image"),
            self.message(type="voice"),
            self.message(
                type="reply",
                reply={
                    "type": "buttons_reply",
                    "buttons_reply": {
                        "id": "invalid:id"
                    }
                }
            ),
            missing_from_me
        ]

        result = self.parse(*messages)

        self.assertEqual(
            result.messages,
            ()
        )

        self.assertEqual(
            result.ignored_count,
            len(messages)
        )

    def test_ignore_non_message_events(self):

        events = [
            {
                "type": "statuses",
                "event": "post"
            },
            {
                "type": "messages",
                "event": "patch"
            },
            {
                "type": "messages",
                "event": "put"
            }
        ]

        for event in events:

            with self.subTest(event=event):

                payload = self.payload(
                    self.message()
                )

                payload["event"] = event

                result = self.parser.parse(
                    payload,
                    channel=self.channel
                )

                self.assertEqual(
                    result.messages,
                    ()
                )

    def test_channel_mismatch(self):

        payload = self.payload(
            self.message()
        )

        payload["channel_id"] = "OTHER-CHANNEL"

        with self.assertRaises(
            WebhookChannelMismatchError
        ):

            self.parser.parse(
                payload,
                channel=self.channel
            )

    def test_invalid_webhook_payload(self):

        invalid_payloads = [
            None,
            [],
            {},
            {
                "channel_id": "SANDBOX-TEST"
            },
            {
                "channel_id": "SANDBOX-TEST",
                "event": {
                    "type": "messages",
                    "event": "post"
                },
                "messages": {}
            }
        ]

        for payload in invalid_payloads:

            with self.assertRaises(WebhookParseError):

                self.parser.parse(
                    payload,
                    channel=self.channel
                )

    def test_parse_link_preview(self):

        result = self.parse(
            self.message(
                type="link_preview",
                link_preview={
                    "body": "https://example.com",
                    "url": "https://example.com"
                }
            )
        )

        message = result.messages[0]

        self.assertEqual(
            message.message_type,
            "text"
        )

        self.assertEqual(
            message.text,
            "https://example.com"
        )


if __name__ == "__main__":
    unittest.main()