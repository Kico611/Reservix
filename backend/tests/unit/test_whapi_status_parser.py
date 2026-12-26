import unittest
from datetime import datetime, timezone
from integrations.whatsapp.v2.whapi_status_parser import (
    normalize_provider_status, parse_status_receipts, valid_provider_id,
)


class TestWhapiStatusParser(unittest.TestCase):
    def test_documented_mapping(self):
        for source, expected in (("pending", "accepted"), ("sent", "sent"),
                                 ("delivered", "delivered"), ("read", "read"), ("failed", "failed")):
            self.assertEqual(normalize_provider_status(source), expected)
        for source in (None, {}, "played", "deleted", "unknown"):
            self.assertIsNone(normalize_provider_status(source))

    def test_string_timestamp(self):
        rows, ignored = parse_status_receipts([{"id": "msg-1", "status": "delivered",
            "code": 3, "timestamp": "1800000000", "recipient_id": "38763123456@s.whatsapp.net"}])
        self.assertEqual(ignored, 0)
        self.assertEqual(rows[0].status, "delivered")
        self.assertEqual(rows[0].occurred_at, datetime.fromtimestamp(1800000000, timezone.utc))

    def test_missing_or_invalid_timestamp_is_not_invented(self):
        for value in (None, True, "bad", -1, 10**30):
            rows, ignored = parse_status_receipts([{"id": "m", "status": "sent", "timestamp": value}])
            self.assertEqual(ignored, 0)
            self.assertIsNone(rows[0].occurred_at)

    def test_integer_timestamp(self):
        rows, ignored = parse_status_receipts([{"id": "m", "status": "sent", "timestamp": 1800000000}])
        self.assertEqual(ignored, 0)
        self.assertIsNotNone(rows[0].occurred_at)

    def test_invalid_and_nonprivate(self):
        raw = [None, {}, {"id": "a b", "status": "sent"}, {"id": "m", "status": "deleted"},
               {"id": "m", "status": "read", "recipient_id": "stories"},
               {"id": "m", "status": "read", "recipient_id": "123@g.us"}]
        self.assertEqual(parse_status_receipts(raw), ((), len(raw)))

    def test_repeated_events_preserved_for_repository_dedup(self):
        rows, ignored = parse_status_receipts([{"id": "m", "status": "read"},
            {"id": "m", "status": "sent"}, {"id": "m", "status": "read"}])
        self.assertEqual(ignored, 0)
        self.assertEqual([r.status for r in rows], ["read", "sent", "read"])

    def test_message_id(self):
        self.assertTrue(valid_provider_id("test-1"))
        for value in (None, "", "a b", "a\n", "x" * 256):
            self.assertFalse(valid_provider_id(value))
