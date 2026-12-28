import unittest
from datetime import timedelta
from integrations.whatsapp.v2.whapi_channel_health import ChannelHealth, HealthObservation
from services.postgres.runtime.health_scheduler import interval_for


class TestHealthSchedulePolicy(unittest.TestCase):
    def test_healthy(self):
        self.assertEqual(interval_for(HealthObservation(ChannelHealth.AUTH, 200)), timedelta(minutes=5))

    def test_unhealthy(self):
        self.assertEqual(interval_for(HealthObservation(ChannelHealth.QR, 200)), timedelta(minutes=1))

    def test_rate_limit(self):
        self.assertEqual(interval_for(HealthObservation(ChannelHealth.UNKNOWN, 429, "health_http_429")), timedelta(minutes=5))
