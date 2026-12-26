import unittest

import httpx

from integrations.whatsapp.v2.whapi_message_lookup import MessageLookupError, WhapiMessageLookup


class TestWhapiMessageLookup(unittest.TestCase):
    def lookup(self, payload=None, *, code=200, failure=False, message_id="provider-1"):
        requests = []
        def handler(request):
            requests.append(request)
            if failure:
                raise httpx.ReadTimeout("test", request=request)
            return httpx.Response(code, json=payload)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            lookup = WhapiMessageLookup(client=client, token="test-token")
            try:
                return lookup.get_status(message_id), requests
            finally:
                self.requests = requests

    def test_get_only(self):
        status, calls = self.lookup({"id": "provider-1", "from_me": True, "status": "read"})
        self.assertEqual(status, "read")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].method, "GET")
        self.assertEqual(str(calls[0].url), "https://gate.whapi.cloud/messages/provider-1")
        self.assertEqual(calls[0].headers["Authorization"], "Bearer test-token")

    def test_normalizes_supported_statuses(self):
        for raw, expected in [("pending", "accepted"), ("sent", "sent"), ("delivered", "delivered"),
                              ("read", "read"), ("failed", "failed")]:
            with self.subTest(raw=raw):
                self.assertEqual(self.lookup({"message": {"id": "provider-1", "from_me": True,
                                                          "status": raw}})[0], expected)

    def test_wrong_identity_or_direction(self):
        for data in [{"id": "wrong", "from_me": True}, {"id": "provider-1", "from_me": False},
                     {"id": "provider-1"}]:
            with self.assertRaisesRegex(MessageLookupError, "lookup_identity_mismatch"):
                self.lookup({**data, "status": "read"})

    def test_unknown_status(self):
        with self.assertRaisesRegex(MessageLookupError, "unsupported_lookup_status"):
            self.lookup({"id": "provider-1", "from_me": True, "status": "deleted"})

    def test_http_errors_never_retry(self):
        for code in (302, 401, 404, 429, 500):
            with self.subTest(code=code):
                with self.assertRaisesRegex(MessageLookupError, f"lookup_http_{code}"):
                    self.lookup({}, code=code)
                self.assertEqual(len(self.requests), 1)

    def test_timeout(self):
        with self.assertRaisesRegex(MessageLookupError, "lookup_network_error"):
            self.lookup(failure=True)
        self.assertEqual(len(self.requests), 1)

    def test_invalid_ids_never_make_request(self):
        for invalid in ("", "..", "a/b", "a?b", "a%2f", "a b"):
            with self.assertRaisesRegex(MessageLookupError, "invalid_provider_id"):
                self.lookup(message_id=invalid)
            self.assertEqual(self.requests, [])
