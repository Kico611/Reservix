import json
import unittest

from dataclasses import replace
from uuid import uuid4

import httpx

from integrations.whatsapp.v2 import (
    ChannelConfig,
    WhatsAppRecipient,
    MessageOption,
    EnvironmentCredentialResolver,
    WhatsAppProviderFactory,
    WhatsAppGateway,
)

from integrations.whatsapp.v2.exceptions import (
    CredentialError,
    ChannelUnavailableError,
    UnsupportedProviderError,
    InvalidRecipientError,
    InvalidMessageError,
    MessageRejectedError,
    MessageDeliveryUnknownError,
)


class TestWhatsAppV2(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):

        self.requests = []

        self.response_status = 200

        self.response_data = {
            "sent": True,
            "message": {
                "id": "test-message-id",
                "status": "pending"
            }
        }

        self.simulate_timeout = False

        def handler(request):

            self.requests.append(request)

            if self.simulate_timeout:

                raise httpx.ReadTimeout(
                    "Test timeout",
                    request=request
                )

            return httpx.Response(
                self.response_status,
                json=self.response_data
            )

        transport = httpx.MockTransport(
            handler
        )

        self.client = httpx.AsyncClient(
            transport=transport
        )

        self.addAsyncCleanup(
            self.client.aclose
        )

        self.channel = ChannelConfig(
            id=uuid4(),
            provider="whapi",
            provider_channel_id="test-channel-a",
            credential_ref=(
                "env:RESERVIX_WHATSAPP_TEST_A"
            ),
            status="active"
        )

        self.other_channel = ChannelConfig(
            id=uuid4(),
            provider="whapi",
            provider_channel_id="test-channel-b",
            credential_ref=(
                "env:RESERVIX_WHATSAPP_TEST_B"
            ),
            status="active"
        )

        self.recipient = WhatsAppRecipient(
            identifier_type="phone",
            identifier_value="+38763123456"
        )

        self.resolver = (
            EnvironmentCredentialResolver(
                environ={
                    "RESERVIX_WHATSAPP_TEST_A":
                        "fake-token-a",

                    "RESERVIX_WHATSAPP_TEST_B":
                        "fake-token-b"
                }
            )
        )

        self.factory = WhatsAppProviderFactory(
            client=self.client,
            credential_resolver=self.resolver
        )

        self.gateway = WhatsAppGateway(
            self.factory
        )

    def last_payload(self):

        return json.loads(
            self.requests[-1].content
        )

    @staticmethod
    def options(count):

        return [
            MessageOption(
                id=f"option_{index}",
                title=f"Opcija {index}"
            )
            for index in range(1, count + 1)
        ]

    async def test_send_text(self):

        result = await self.gateway.send_text(
            channel=self.channel,
            recipient=self.recipient,
            text="Testna poruka"
        )

        request = self.requests[-1]

        self.assertEqual(
            request.url.path,
            "/messages/text"
        )

        self.assertEqual(
            request.headers["Authorization"],
            "Bearer fake-token-a"
        )

        self.assertEqual(
            self.last_payload(),
            {
                "to": "38763123456@s.whatsapp.net",
                "body": "Testna poruka"
            }
        )

        self.assertEqual(
            result.message_id,
            "test-message-id"
        )

        self.assertEqual(
            result.channel_id,
            self.channel.id
        )

        self.assertEqual(
            result.provider_status,
            "pending"
        )

        self.assertFalse(result.delivered)

    async def test_send_to_lid(self):

        recipient = WhatsAppRecipient(
            identifier_type="lid",
            identifier_value="123456789@lid"
        )

        await self.gateway.send_text(
            channel=self.channel,
            recipient=recipient,
            text="LID test"
        )

        self.assertEqual(
            self.last_payload()["to"],
            "123456789@lid"
        )

    async def test_channel_specific_credentials(self):

        await self.gateway.send_text(
            channel=self.channel,
            recipient=self.recipient,
            text="Kanal A"
        )

        await self.gateway.send_text(
            channel=self.other_channel,
            recipient=self.recipient,
            text="Kanal B"
        )

        self.assertEqual(
            self.requests[0].headers["Authorization"],
            "Bearer fake-token-a"
        )

        self.assertEqual(
            self.requests[1].headers["Authorization"],
            "Bearer fake-token-b"
        )

    async def test_quick_reply_buttons(self):

        await self.gateway.send_menu(
            channel=self.channel,
            recipient=self.recipient,
            text="Odaberite opciju",
            options=self.options(3)
        )

        payload = self.last_payload()

        self.assertEqual(
            self.requests[-1].url.path,
            "/messages/interactive"
        )

        self.assertEqual(
            payload["type"],
            "button"
        )

        buttons = payload["action"]["buttons"]

        self.assertEqual(len(buttons), 3)

        self.assertEqual(
            buttons[0],
            {
                "type": "quick_reply",
                "id": "option_1",
                "title": "Opcija 1"
            }
        )

    async def test_interactive_list(self):

        await self.gateway.send_menu(
            channel=self.channel,
            recipient=self.recipient,
            text="Odaberite termin",
            options=self.options(6)
        )

        payload = self.last_payload()

        self.assertEqual(
            payload["type"],
            "list"
        )

        rows = (
            payload["action"]["list"]
            ["sections"][0]["rows"]
        )

        self.assertEqual(len(rows), 6)

        self.assertEqual(
            rows[0]["id"],
            "option_1"
        )

    async def test_text_menu_fallback(self):

        await self.gateway.send_menu(
            channel=self.channel,
            recipient=self.recipient,
            text="Odaberite uslugu",
            options=self.options(3),
            force_text=True
        )

        self.assertEqual(
            self.requests[-1].url.path,
            "/messages/text"
        )

        body = self.last_payload()["body"]

        self.assertIn("1. Opcija 1", body)
        self.assertIn("2. Opcija 2", body)
        self.assertIn("3. Opcija 3", body)

    async def test_invalid_recipient(self):

        invalid_recipients = [
            WhatsAppRecipient(
                "phone",
                "invalid-phone"
            ),
            WhatsAppRecipient(
                "lid",
                "invalid-lid"
            ),
            WhatsAppRecipient(
                "bsuid",
                "test-bsuid"
            ),
            WhatsAppRecipient(
                "group",
                "123456@g.us"
            )
        ]

        for recipient in invalid_recipients:

            with self.subTest(recipient=recipient):

                with self.assertRaises(
                    InvalidRecipientError
                ):

                    await self.gateway.send_text(
                        channel=self.channel,
                        recipient=recipient,
                        text="Test"
                    )

        self.assertEqual(len(self.requests), 0)

    async def test_invalid_menu(self):

        invalid_options = [
            [],
            self.options(11),
            [
                MessageOption("duplicate", "Prva"),
                MessageOption("duplicate", "Druga")
            ]
        ]

        for options in invalid_options:

            with self.assertRaises(
                InvalidMessageError
            ):

                await self.gateway.send_menu(
                    channel=self.channel,
                    recipient=self.recipient,
                    text="Test",
                    options=options
                )

        self.assertEqual(len(self.requests), 0)

    async def test_channel_and_credentials_validation(self):

        inactive_channel = replace(
            self.channel,
            status="inactive"
        )

        with self.assertRaises(
            ChannelUnavailableError
        ):

            await self.gateway.send_text(
                channel=inactive_channel,
                recipient=self.recipient,
                text="Test"
            )

        missing_credentials = replace(
            self.channel,
            credential_ref=(
                "env:RESERVIX_WHATSAPP_MISSING"
            )
        )

        with self.assertRaises(CredentialError):

            await self.gateway.send_text(
                channel=missing_credentials,
                recipient=self.recipient,
                text="Test"
            )

        with self.assertRaises(CredentialError):

            self.resolver.resolve(
                "env:UNRELATED_SECRET"
            )

        unsupported_channel = replace(
            self.channel,
            provider="infobip"
        )

        with self.assertRaises(
            UnsupportedProviderError
        ):

            await self.gateway.send_text(
                channel=unsupported_channel,
                recipient=self.recipient,
                text="Test"
            )

        self.assertEqual(len(self.requests), 0)

    async def test_provider_rejection(self):

        self.response_status = 401

        with self.assertRaises(
            MessageRejectedError
        ) as error:

            await self.gateway.send_text(
                channel=self.channel,
                recipient=self.recipient,
                text="Test"
            )

        self.assertEqual(
            error.exception.status_code,
            401
        )

    async def test_timeout_does_not_retry(self):

        self.simulate_timeout = True

        with self.assertRaises(
            MessageDeliveryUnknownError
        ):

            await self.gateway.send_text(
                channel=self.channel,
                recipient=self.recipient,
                text="Test"
            )

        self.assertEqual(
            len(self.requests),
            1
        )

    async def test_missing_message_id(self):

        self.response_data = {
            "sent": True
        }

        with self.assertRaises(
            MessageDeliveryUnknownError
        ):

            await self.gateway.send_text(
                channel=self.channel,
                recipient=self.recipient,
                text="Test"
            )

    async def test_delivery_status(self):

        self.response_data = {
            "sent": True,
            "message": {
                "id": "delivered-message-id",
                "status": "delivered"
            }
        }

        result = await self.gateway.send_text(
            channel=self.channel,
            recipient=self.recipient,
            text="Test"
        )

        self.assertTrue(result.delivered)

    async def test_unsuccessful_provider_payload(self):

        self.response_data = {
            "sent": False
        }

        with self.assertRaises(
            MessageRejectedError
        ):

            await self.gateway.send_text(
                channel=self.channel,
                recipient=self.recipient,
                text="Test"
            )


if __name__ == "__main__":
    unittest.main()