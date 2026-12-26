import unittest
from datetime import datetime, timezone, timedelta
from uuid import uuid4
from core.rate_limit_policy import minute_window, sender_quota, outbound_quotas, inbound_channel_quota

class TestRateLimitPolicy(unittest.TestCase):
    def test_minute_boundary(self):
        now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
        window, delay = minute_window(now)
        self.assertEqual(delay, 60)
        self.assertEqual(minute_window(now + timedelta(seconds=59.9)), (window, 1))
        self.assertEqual(minute_window(now + timedelta(minutes=1)), (window+1, 60))

    def test_naive_rejected(self):
        with self.assertRaises(ValueError):
            minute_window(datetime(2027, 1, 1))

    def test_sender_scope(self):
        cid, other = uuid4(), uuid4()
        a = sender_quota(cid, 'phone', '+38763123456')
        self.assertEqual(a, sender_quota(cid, 'phone', '+38763123456'))
        self.assertNotEqual(a.subject, sender_quota(other, 'phone', '+38763123456').subject)
        self.assertNotEqual(a.subject, sender_quota(cid, 'lid', '+38763123456').subject)
        self.assertNotIn('+38763123456', a.subject)
        self.assertLessEqual(len(a.subject), 110)

    def test_outbound_scope(self):
        cid, other = uuid4(), uuid4()
        a, p = outbound_quotas(cid, ' Whapi ')
        b, q = outbound_quotas(other, 'whapi')
        self.assertNotEqual(a, b)
        self.assertEqual(p, q)
        self.assertIsNone(p.channel_id)
        self.assertNotEqual(a.scope, inbound_channel_quota(cid).scope)
