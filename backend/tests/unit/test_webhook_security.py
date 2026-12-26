import unittest

from core.webhook_security import db_safe_text, strict_json_loads


class TestWebhookSecurity(unittest.TestCase):
    def test_strict_json_valid_unicode(self):
        self.assertEqual(strict_json_loads(bytearray('{"name":"Željko ✂️"}'.encode())), {"name": "Željko ✂️"})

    def test_duplicate_keys_nested_and_root(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":{"y":0,"y":1}}', b'{"x":1,"\\u0078":2}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                strict_json_loads(raw)

    def test_nonfinite_numbers(self):
        for value in (b'NaN', b'Infinity', b'-Infinity', b'1e999'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                strict_json_loads(b'{"x":'+value+b'}')
        self.assertEqual(strict_json_loads(b'{"x":1.5}'), {"x":1.5})

    def test_invalid_utf8_and_utf16_rejected(self):
        for raw in (b'{"x":"\xff"}', '{"x":1}'.encode('utf-16')):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                strict_json_loads(raw)

    def test_postgres_compatible_text(self):
        for value in ("Željko ✂️\n", "O'Connor", "\t", "😀"):
            self.assertTrue(db_safe_text(value))
        for value in ("x\x00y", "\ud800", "\udfff", None, 1):
            self.assertFalse(db_safe_text(value))


class TestProviderResponseSecurity(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_provider_message_id_is_unknown(self):
        from uuid import uuid4
        import httpx
        from integrations.whatsapp.v2.contracts import ChannelConfig, WhatsAppRecipient
        from integrations.whatsapp.v2.exceptions import MessageDeliveryUnknownError
        from integrations.whatsapp.v2.whapi_provider import WhapiProvider
        channel = ChannelConfig(id=uuid4(), provider="whapi", provider_channel_id="test",
                                credential_ref="env:RESERVIX_WHATSAPP_TEST", status="active")
        for invalid_id in ("", "id with spaces", "x"*256, "id\x00"):
            with self.subTest(invalid_id=repr(invalid_id)):
                transport = httpx.MockTransport(lambda req: httpx.Response(200,
                    json={"sent": True, "message": {"id": invalid_id, "status": "sent"}}))
                async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
                    provider = WhapiProvider(channel=channel, token="fixture-token", client=client)
                    with self.assertRaises(MessageDeliveryUnknownError):
                        await provider.send_text(WhatsAppRecipient("phone", "+38763123456"), "Test")

    async def test_valid_provider_message_id_still_accepted(self):
        from uuid import uuid4
        import httpx
        from integrations.whatsapp.v2.contracts import ChannelConfig, WhatsAppRecipient
        from integrations.whatsapp.v2.whapi_provider import WhapiProvider
        channel = ChannelConfig(id=uuid4(), provider="whapi", provider_channel_id="test",
                                credential_ref="env:RESERVIX_WHATSAPP_TEST", status="active")
        transport = httpx.MockTransport(lambda req: httpx.Response(200,
            json={"sent": True, "message": {"id": "valid-fixture-id", "status": "sent"}}))
        async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
            provider = WhapiProvider(channel=channel, token="fixture-token", client=client)
            result = await provider.send_text(WhatsAppRecipient("phone", "+38763123456"), "Test")
            self.assertEqual(result.message_id, "valid-fixture-id")
