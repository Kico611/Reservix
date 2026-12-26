import unittest
import httpx
from integrations.whatsapp.v2.whapi_channel_health import (
    ChannelHealth, check_whapi_health, parse_health,
)


class TestWhapiChannelHealth(unittest.TestCase):
    def test_documented_statuses(self):
        for status in ("AUTH", "INIT", "LAUNCH", "QR", "STOP", "SYNC_ERROR"):
            with self.subTest(status=status):
                result = parse_health({"status": {"text": status}}, expected_channel_id="TEST")
                self.assertEqual(result.status.value, status)
                self.assertEqual(result.authorized, status == "AUTH")

    def test_envelope(self):
        result = parse_health({"channel_id": "TEST", "health": {"status": {"text": "AUTH"}}},
                              expected_channel_id="TEST")
        self.assertTrue(result.authorized)

    def test_identity_mismatch(self):
        result = parse_health({"channel_id": "OTHER", "status": {"text": "AUTH"}},
                              expected_channel_id="TEST")
        self.assertEqual(result.error_code, "channel_identity_mismatch")
        self.assertFalse(result.authorized)

    def test_malformed_and_unknown(self):
        for payload in (None, [], {}, {"status": "AUTH"}, {"status": {"text": "SECRET"}}):
            result = parse_health(payload, expected_channel_id="TEST")
            self.assertEqual(result.status, ChannelHealth.UNKNOWN)
            self.assertIsNotNone(result.error_code)
            self.assertNotIn("SECRET", repr(result))

    def test_only_get_no_wakeup(self):
        def handler(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "gate.whapi.cloud")
            self.assertEqual(request.url.path, "/health")
            self.assertEqual(request.url.params["wakeup"], "false")
            self.assertEqual(request.headers["Authorization"], "Bearer test-token")
            return httpx.Response(200, json={"status": {"text": "AUTH"}})
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = check_whapi_health(client=client, token="test-token", expected_channel_id="TEST")
        self.assertTrue(result.authorized)

    def test_http_failures_no_retry(self):
        for code in (401, 403, 429, 500, 302):
            calls = []
            def handler(request):
                calls.append(request)
                return httpx.Response(code, headers={"Location": "https://example.com"}, text="private-body")
            with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
                result = check_whapi_health(client=client, token="test-token", expected_channel_id="TEST")
            self.assertEqual(len(calls), 1)
            self.assertEqual(result.error_code, f"health_http_{code}")
            self.assertNotIn("private-body", repr(result))

    def test_timeout(self):
        def handler(request):
            raise httpx.ReadTimeout("private details", request=request)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = check_whapi_health(client=client, token="test-token", expected_channel_id="TEST")
        self.assertEqual(result.error_code, "health_network_error")
        self.assertFalse(result.authorized)

    def test_invalid_token_no_request(self):
        def handler(request):
            self.fail("Must not request")
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = check_whapi_health(client=client, token="bad token", expected_channel_id="TEST")
        self.assertEqual(result.error_code, "credential_unavailable")

    def test_invalid_json(self):
        with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text="no json"))) as client:
            result = check_whapi_health(client=client, token="test-token", expected_channel_id="TEST")
        self.assertEqual(result.error_code, "invalid_health_response")


if __name__ == "__main__":
    unittest.main()
