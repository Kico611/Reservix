"""Exercise real PostgreSQL queries using the existing rollback-isolated workspace fixture."""
import os
import unittest


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestPlatformDashboard(unittest.TestCase):
    def setUp(self):
        from test_postgres_workspaces import TestPostgresWorkspaces
        TestPostgresWorkspaces.setUp(self)
        from services.postgres.admin.platform_dashboard import PlatformDashboardService
        self.dashboard = PlatformDashboardService(self.factory)

    def test_access(self):
        from services.auth.authorization_service import AccessDenied, AuthenticationRequired
        with self.assertRaises(AuthenticationRequired):
            self.dashboard.overview(None)
        for token in (self.owner_token,self.worker_token):
            with self.assertRaises(AccessDenied):
                self.dashboard.overview(token)

    def test_overview_counts_and_no_sensitive_fields(self):
        before=self.dashboard.overview(self.super_token)
        self.assertEqual(len(before['appointments']['days']),7)
        self.assertEqual(before['appointments']['today'],before['appointments']['days'][-1]['count'])
        self.assertEqual(sum(before['health'].values()),before['channels']['active'])
        self.assertEqual(sum(before['workers'].values()),before['channels']['active'])
        self.assertEqual(before['salons']['active'],sum(before['salons'][k] for k in ('basic','pro','mixed','without_active_channel')))
        self.assertEqual(before['alerts']['monitor_status'],'not_running')
        self.assertNotIn('credential_ref',str(before))
        self.assertNotIn('password_hash',str(before))
        from repositories.postgres import SalonRepository, TenantRepository
        with self.factory.begin() as s:
            tid=TenantRepository(s).create(name='Dashboard count test').id
            SalonRepository(s).create(tenant_id=tid,name='Dashboard count test',city='Mostar',country='BA',currency='BAM',timezone='Europe/Sarajevo')
        after=self.dashboard.overview(self.super_token)
        self.assertEqual(after['salons']['active'],before['salons']['active']+1)
        self.assertEqual(after['salons']['without_active_channel'],before['salons']['without_active_channel']+1)
