import unittest

from dataclasses import replace
from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.webhook_v2 import (
    create_webhook_v2_router,
    MAX_BODY_BYTES,
)

from integrations.whatsapp.v2 import (
    ChannelConfig,
)

from integrations.whatsapp.v2.webhook_auth import (
    WebhookAuthenticator,
)

from integrations.whatsapp.v2.exceptions import (
    ChannelUnavailableError,
)

from services.postgres.webhook_processor import (
    WebhookProcessor,
    WebhookProcessingResult,
)


class TestWebhookV2(unittest.TestCase):

    def setUp(self):

        self.channel = ChannelConfig(
            id=uuid4(),
            provider="whapi",
            provider_channel_id="TEST-CHANNEL",
            credential_ref=(
                "env:RESERVIX_WHATSAPP_TEST"
            ),
            status="active"
        )

        self.secret = "a" * 43

        self.authenticator = WebhookAuthenticator(
            environ={
                WebhookAuthenticator.variable_name(
                    self.channel.id
                ): self.secret
            }
        )

        self.processor = Mock(
            spec=WebhookProcessor
        )

        self.processor.get_channel.return_value = (
            self.channel
        )

        self.processor.process_batch.return_value = (
            WebhookProcessingResult(
                processed=1,
                duplicates=0
            )
        )

        app = FastAPI()

        app.include_router(
            create_webhook_v2_router(
                processor=self.processor,
                authenticator=self.authenticator
            )
        )

        self.client = TestClient(
            app,
            raise_server_exceptions=False
        )

        self.addCleanup(self.client.close)

        self.url = (
            f"/webhook/v2/{self.channel.id}"
        )

        self.headers = {
            "X-Reservix-Webhook-Secret": self.secret
        }

    def payload(self):

        return {
            "channel_id": "TEST-CHANNEL",
            "event": {
                "type": "messages",
                "event": "post"
            },
            "messages": [
                {
                    "id": "test-message",
                    "from_me": False,
                    "type": "text",
                    "chat_id": "38763123456@s.whatsapp.net",
                    "timestamp": 1800000000,
                    "text": {
                        "body": "Zelim termin"
                    }
                }
            ]
        }

    def test_valid_webhook(self):

        response = self.client.post(
            self.url,
            json=self.payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json(),
            {
                "status": "ok",
                "processed": 1,
                "duplicates": 0,
                "ignored": 0
            }
        )

        self.processor.get_channel.assert_called_once_with(
            self.channel.id
        )

        arguments = (
            self.processor.process_batch
            .call_args.kwargs
        )

        self.assertEqual(
            arguments["channel"],
            self.channel
        )

        message = arguments["messages"][0]

        self.assertEqual(
            message.text,
            "Zelim termin"
        )

        self.assertEqual(
            message.sender.identifier_value,
            "+38763123456"
        )

    def test_missing_and_invalid_secret(self):

        invalid_headers = [
            {},
            {
                "X-Reservix-Webhook-Secret": "b" * 43
            }
        ]

        for headers in invalid_headers:

            response = self.client.post(
                self.url,
                json=self.payload(),
                headers=headers
            )

            self.assertEqual(
                response.status_code,
                401
            )

        self.processor.get_channel.assert_not_called()
        self.processor.process_batch.assert_not_called()

    def test_secret_is_channel_specific(self):

        other_channel_id = uuid4()

        response = self.client.post(
            f"/webhook/v2/{other_channel_id}",
            json=self.payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 401)

        self.processor.get_channel.assert_not_called()

    def test_unknown_channel(self):

        self.processor.get_channel.return_value = None

        response = self.client.post(
            self.url,
            json=self.payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 404)

        self.processor.process_batch.assert_not_called()

    def test_inactive_channel(self):

        self.processor.get_channel.return_value = (
            replace(
                self.channel,
                status="inactive"
            )
        )

        response = self.client.post(
            self.url,
            json=self.payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 503)

        self.processor.process_batch.assert_not_called()

    def test_channel_mismatch(self):

        payload = self.payload()

        payload["channel_id"] = "OTHER-CHANNEL"

        response = self.client.post(
            self.url,
            json=payload,
            headers=self.headers
        )

        self.assertEqual(response.status_code, 403)

        self.processor.process_batch.assert_not_called()

    def test_invalid_payload(self):

        invalid_payloads = [
            {},
            [],
            {
                "channel_id": "TEST-CHANNEL"
            }
        ]

        for payload in invalid_payloads:

            response = self.client.post(
                self.url,
                json=payload,
                headers=self.headers
            )

            self.assertEqual(
                response.status_code,
                400
            )

        self.processor.process_batch.assert_not_called()

    def test_invalid_json(self):

        response = self.client.post(
            self.url,
            content=b"{invalid-json",
            headers={
                **self.headers,
                "Content-Type": "application/json"
            }
        )

        self.assertEqual(response.status_code, 400)

    def test_unsupported_content_type(self):

        response = self.client.post(
            self.url,
            content="test",
            headers={
                **self.headers,
                "Content-Type": "text/plain"
            }
        )

        self.assertEqual(response.status_code, 415)

    def test_payload_size_limit(self):

        response = self.client.post(
            self.url,
            content=b"x" * (MAX_BODY_BYTES + 1),
            headers={
                **self.headers,
                "Content-Type": "application/json"
            }
        )

        self.assertEqual(response.status_code, 413)

        self.processor.process_batch.assert_not_called()

    def test_batch_size_limit(self):

        payload = self.payload()

        payload["messages"] *= 101

        response = self.client.post(
            self.url,
            json=payload,
            headers=self.headers
        )

        self.assertEqual(response.status_code, 413)

        self.processor.process_batch.assert_not_called()

    def test_ignored_message_acknowledged(self):
        self.processor.process_batch.return_value = WebhookProcessingResult(processed=0, duplicates=0, ignored=1)
        response = self.client.post(self.url, json=self.payload(), headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "processed": 0, "duplicates": 0, "ignored": 1})

    def test_duplicate_message_response(self):

        self.processor.process_batch.return_value = (
            WebhookProcessingResult(
                processed=0,
                duplicates=1
            )
        )

        response = self.client.post(
            self.url,
            json=self.payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["duplicates"],
            1
        )

    def test_channel_unavailable_during_processing(self):

        self.processor.process_batch.side_effect = (
            ChannelUnavailableError(
                "Channel unavailable"
            )
        )

        response = self.client.post(
            self.url,
            json=self.payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 503)

    def status_payload(self, action="post"):
        return {"channel_id": "TEST-CHANNEL", "event": {"type": "statuses", "event": action},
                "statuses": [{"id": "provider-1", "status": "delivered", "timestamp": "1800000000"}]}

    def test_status_post_and_put(self):
        self.processor.process_status_batch.return_value = WebhookProcessingResult(processed=1, duplicates=0)
        for action in ("post", "put"):
            response = self.client.post(self.url, json=self.status_payload(action), headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["processed"], 1)
            self.assertEqual(self.processor.process_status_batch.call_args.kwargs["receipts"][0].status, "delivered")
        self.processor.process_batch.assert_not_called()

    def test_status_auth_and_channel_mismatch(self):
        self.assertEqual(self.client.post(self.url, json=self.status_payload()).status_code, 401)
        payload = self.status_payload()
        payload["channel_id"] = "OTHER-CHANNEL"
        self.assertEqual(self.client.post(self.url, json=payload, headers=self.headers).status_code, 403)
        self.processor.process_status_batch.assert_not_called()

    def test_status_bad_batch(self):
        payload = self.status_payload()
        payload["statuses"] *= 101
        self.assertEqual(self.client.post(self.url, json=payload, headers=self.headers).status_code, 413)
        payload["statuses"] = {}
        self.assertEqual(self.client.post(self.url, json=payload, headers=self.headers).status_code, 400)
        self.processor.process_status_batch.assert_not_called()

    def test_status_processing_error(self):
        self.processor.process_status_batch.side_effect = RuntimeError("database unavailable")
        response = self.client.post(self.url, json=self.status_payload(), headers=self.headers)
        self.assertEqual(response.status_code, 500)

    def test_channel_rate_limit_retry_after(self):
        from core.rate_limit_policy import InboundRateLimited
        self.processor.process_batch.side_effect = InboundRateLimited(17)
        response = self.client.post(self.url, json=self.payload(), headers=self.headers)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "17")
        self.processor.process_status_batch.assert_not_called()

    def test_processing_failure(self):

        self.processor.process_batch.side_effect = (
            RuntimeError(
                "Simulated processing failure"
            )
        )

        response = self.client.post(
            self.url,
            json=self.payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 500)


if __name__ == "__main__":
    unittest.main()