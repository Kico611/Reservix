import unittest
from unittest.mock import Mock
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.admin.dashboard_router import create_dashboard_router
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.auth.session_policy import issue_token


class TestDashboardRouter(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        app=FastAPI(); app.include_router(create_dashboard_router(self.service))
        self.client=TestClient(app); self.addCleanup(self.client.close)
        self.tenant,self.salon,self.employee=uuid4(),uuid4(),uuid4()
        self.token=issue_token()
        self.query={'tenant_id':str(self.tenant),'salon_id':str(self.salon)}

    def test_owner_and_employee_scope_forwarded(self):
        self.service.overview.return_value={'counts':{}}
        for employee in (None,self.employee):
            q=dict(self.query)
            if employee: q['employee_id']=str(employee)
            r=self.client.get('/api/admin/dashboard',params=q,headers={'Cookie':'reservix_session='+self.token})
            self.assertEqual(r.status_code,200); self.assertEqual(r.headers['cache-control'],'no-store')
            self.service.overview.assert_called_with(self.token,self.tenant,self.salon,employee)

    def test_auth_errors(self):
        for exc,code in [(AuthenticationRequired(),401),(AccessDenied(),403)]:
            self.service.overview.side_effect=exc
            r=self.client.get('/api/admin/dashboard',params=self.query)
            self.assertEqual(r.status_code,code); self.assertEqual(r.headers['cache-control'],'no-store')

    def test_bad_uuid(self):
        r=self.client.get('/api/admin/dashboard',params={'tenant_id':'bad','salon_id':str(self.salon)})
        self.assertEqual(r.status_code,422); self.service.overview.assert_not_called()
