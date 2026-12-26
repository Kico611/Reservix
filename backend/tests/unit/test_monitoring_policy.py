import unittest
from datetime import datetime, timedelta, timezone
from core.monitoring_policy import channel_findings, maintenance_findings


class TestMonitoringPolicy(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
        self.row = dict(last_checked_at=self.now, next_check_at=self.now+timedelta(minutes=5),
            incident_id=None, intervention_required=False, circuit_reason=None, blocked_until=None,
            pending_overdue=0, stale_claims=0, unknown_count=0, recent_failures=0)

    def findings(self, **changes):
        return {f.code: f for f in channel_findings(self.row | changes, now=self.now, health=True, outbox=True)}

    def test_healthy(self):
        self.assertEqual(self.findings(), {})

    def test_missing_and_overdue(self):
        self.assertIn('health_missing', self.findings(last_checked_at=None))
        self.assertEqual(self.findings(last_checked_at=self.now-timedelta(minutes=11))['health_overdue'].severity, 'critical')
        self.assertIn('health_overdue', self.findings(next_check_at=self.now-timedelta(minutes=4)))

    def test_incident_escalation(self):
        self.assertFalse(self.findings(incident_id=1)['health_incident'].intervention_required)
        self.assertTrue(self.findings(incident_id=1, intervention_required=True)['health_incident'].intervention_required)

    def test_manual_and_timed_circuit(self):
        self.assertTrue(self.findings(circuit_reason='http_401')['circuit_open'].intervention_required)
        self.assertFalse(self.findings(circuit_reason='http_429', blocked_until=self.now+timedelta(minutes=1))['circuit_open'].intervention_required)
        self.assertNotIn('circuit_open', self.findings(circuit_reason='http_429', blocked_until=self.now))

    def test_queue_metrics(self):
        f = self.findings(pending_overdue=2, stale_claims=1, unknown_count=3, recent_failures=5)
        self.assertEqual(f['outbox_pending_overdue'].metric, 2)
        self.assertTrue(f['outbox_unknown'].intervention_required)
        self.assertEqual(f['outbox_stale_claim'].severity, 'critical')
        self.assertIn('outbox_failure_burst', f)
        self.assertNotIn('outbox_failure_burst', self.findings(recent_failures=4))

    def test_disabled_features_not_evaluated(self):
        self.assertEqual(channel_findings(self.row | dict(unknown_count=1, last_checked_at=None),
            now=self.now, health=False, outbox=False), [])

    def test_maintenance_grace(self):
        self.assertEqual(maintenance_findings(next_run_at=self.now-timedelta(minutes=5), now=self.now), [])
        self.assertTrue(maintenance_findings(next_run_at=self.now-timedelta(minutes=6), now=self.now)[0].intervention_required)
        self.assertEqual(maintenance_findings(next_run_at=None, now=self.now)[0].code, 'maintenance_overdue')
