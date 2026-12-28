import unittest
from unittest.mock import Mock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.admin.workspace_router import create_workspace_router
from services.auth.authorization_service import AuthenticationRequired, AccessDenied
from services.auth.session_policy import issue_token


class TestWorkspaceRouter(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        app = FastAPI()
        app.include_router(create_workspace_router(self.service))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_cookie_forwarded_and_no_cache(self):
        token = issue_token()
        self.service.list_workspaces.return_value = {'is_super_admin': True, 'workspaces': []}
        response = self.client.get('/api/admin/workspaces', headers={'Cookie': 'reservix_session='+token})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.json(), {'is_super_admin': True, 'workspaces': []})
        self.service.list_workspaces.assert_called_once_with(token)

    def test_auth_required(self):
        self.service.list_workspaces.side_effect = AuthenticationRequired()
        response = self.client.get('/api/admin/workspaces')
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.service.list_workspaces.assert_called_once_with(None)

    def test_denied(self):
        self.service.list_workspaces.side_effect = AccessDenied()
        self.assertEqual(self.client.get('/api/admin/workspaces').status_code, 403)

    def test_duplicate_cookies_rejected(self):
        self.service.list_workspaces.side_effect = AuthenticationRequired()
        cookie = 'reservix_session='+issue_token()+'; reservix_session='+issue_token()
        self.assertEqual(self.client.get('/api/admin/workspaces', headers={'Cookie':cookie}).status_code,401)
        self.service.list_workspaces.assert_called_once_with(None)
