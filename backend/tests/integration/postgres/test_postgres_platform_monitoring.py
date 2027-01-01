import os
import unittest

@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformMonitoring(unittest.TestCase):
    def setUp(self):
        from test_postgres_workspaces import TestPostgresWorkspaces
        TestPostgresWorkspaces.setUp(self)
        from services.postgres.admin.platform_monitoring import PlatformMonitoringService
        self.service = PlatformMonitoringService(self.factory)

    def test_access_and_read_only(self):
        from services.auth.authorization_service import AuthenticationRequired, AccessDenied
        for method in (self.service.overview,self.service.incidents):
            with self.assertRaises(AuthenticationRequired): method(None)
            for token in (self.owner_token,self.worker_token):
                with self.assertRaises(AccessDenied): method(token)
            result = method(self.super_token)
            self.assertEqual(result['monitor']['status'],'not_running')
            for field in ('credential_ref','recipient_value','password_hash','payload'):
                self.assertNotIn(field,str(result))

    def test_incident_filters(self):
        from sqlalchemy import select, func
        from models import OperationalAlert
        with self.factory.begin() as s:
            now=s.scalar(select(func.clock_timestamp()))
            s.add(OperationalAlert(scope='database',code='test_monitoring_alert',severity='critical',intervention_required=True,
                metric=1,observation_count=1,opened_at=now,last_seen_at=now))
        result=self.service.incidents(self.super_token,severity='critical',limit=100)
        self.assertTrue(any(a['code']=='test_monitoring_alert' for a in result['items']))
        self.assertTrue(all(a['severity']=='critical' and a['resolved_at'] is None for a in result['items']))
        self.assertEqual(self.service.incidents(self.super_token,state='open',limit=1)['limit'],1)
        with self.assertRaises(ValueError): self.service.incidents(self.super_token,state='bogus')
