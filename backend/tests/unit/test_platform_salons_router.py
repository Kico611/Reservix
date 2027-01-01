import unittest
from unittest.mock import Mock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.admin.platform_salons_router import create_platform_salons_router
from services.auth.authorization_service import AccessDenied, AuthenticationRequired


class TestPlatformSalonRouter(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        app = FastAPI()
        app.include_router(create_platform_salons_router(self.service, origins=('https://example.test',)))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_authentication_and_authorization_errors(self):
        self.service.list_all.side_effect = AuthenticationRequired()
        self.assertEqual(self.client.get('/api/superadmin/salons').status_code, 401)
        self.service.list_all.side_effect = AccessDenied()
        self.assertEqual(self.client.get('/api/superadmin/salons').status_code, 403)

    def test_origin_required_before_mutation(self):
        result = self.client.post('/api/superadmin/salons', json={'name':'Test','city':'Mostar','country':'BA','tenant_name':'Test'})
        self.assertEqual(result.status_code, 403)
        self.service.create.assert_not_called()

    def test_create_and_strict_payload(self):
        self.service.create.return_value = {'id':'new'}
        headers = {'Origin':'https://example.test'}
        body = {'name':'Test','city':'Mostar','country':'BA','tenant_name':'Test'}
        result = self.client.post('/api/superadmin/salons', json=body, headers=headers)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.headers['cache-control'], 'no-store')
        self.assertEqual(self.client.post('/api/superadmin/salons', json=dict(body,is_active='no'), headers=headers).status_code, 400)
