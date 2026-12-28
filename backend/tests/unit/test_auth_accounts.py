import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.auth.account_router import create_account_router
from services.auth.access_policy import AccessContext, MembershipScope
from services.auth.account_policy import may_reset_account, SETUP_LIFETIME, RESET_LIFETIME
from services.auth.account_service import AccountConflict, InvalidSetup, WrongPassword
from services.auth.authorization_service import AccessDenied, AuthenticationRequired
from services.auth.session_service import LoginLimited, LoginBusy
from services.auth.session_policy import issue_token, COOKIE_NAME


class TestAccountPolicy(unittest.TestCase):
    def setUp(self):
        self.tenant, self.other, self.owner, self.target = (uuid4() for _ in range(4))
        self.actor = AccessContext(self.owner, False, (MembershipScope('owner', self.tenant),))
        self.worker = SimpleNamespace(role='employee', tenant_id=self.tenant, is_active=True)

    def test_owner_can_reset_only_exclusive_worker(self):
        self.assertTrue(may_reset_account(self.actor, self.target, False, [self.worker], self.tenant))
        for forbidden in ([], [SimpleNamespace(role='employee', tenant_id=self.tenant, is_active=False)],
                          [self.worker, SimpleNamespace(role='employee', tenant_id=self.other, is_active=False)],
                          [self.worker, SimpleNamespace(role='owner', tenant_id=self.tenant, is_active=False)]):
            self.assertFalse(may_reset_account(self.actor, self.target, False, forbidden, self.tenant))
        self.assertFalse(may_reset_account(self.actor, self.target, False, [self.worker], self.other))
        self.assertFalse(may_reset_account(self.actor, self.target, True, [self.worker], self.tenant))

    def test_superadmin_and_self_rules(self):
        actor = AccessContext(uuid4(), True, ())
        self.assertTrue(may_reset_account(actor, self.target, False, [], None))
        self.assertFalse(may_reset_account(actor, self.target, True, [], None))
        self.assertFalse(may_reset_account(actor, actor.user_id, False, [], None))
        self.assertFalse(may_reset_account(self.actor, self.owner, False, [self.worker], self.tenant))
        self.assertEqual(SETUP_LIFETIME.total_seconds(), 86400)
        self.assertEqual(RESET_LIFETIME.total_seconds(), 3600)


class TestAccountRoutes(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        self.token = issue_token()
        self.origin = {'Origin': 'https://app.example.com'}
        self.user_id = uuid4()
        self.tenant = uuid4()
        self.service.create_account.return_value = self.result = {
            'user_id': str(self.user_id), 'setup_token': issue_token(), 'expires_at': '2030-01-01T00:00:00+00:00'}
        self.service.reset_password.return_value = self.result
        app = FastAPI()
        app.include_router(create_account_router(self.service, secure=True, origins=('https://app.example.com',)))
        self.client = TestClient(app, base_url='https://app.example.com')
        self.client.cookies.set(COOKIE_NAME, self.token)
        self.addCleanup(self.client.close)
        self.payload = {'email': 'worker@example.com', 'role': 'employee', 'tenant_id': str(self.tenant),
                        'salon_id': str(uuid4()), 'employee_id': str(uuid4())}

    def post(self, path, data=None, headers=None):
        return self.client.post('/api/auth' + path, json=data, headers=self.origin if headers is None else headers)

    def test_create_and_reset(self):
        r = self.post('/accounts', self.payload)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json(), self.result)
        self.assertEqual(r.headers['cache-control'], 'no-store')
        args, kwargs = self.service.create_account.call_args
        self.assertEqual(args, (self.token,))
        self.assertEqual(kwargs['tenant_id'], self.tenant)
        self.assertEqual(kwargs['employee_id'], __import__('uuid').UUID(self.payload['employee_id']))
        r = self.post(f'/accounts/{self.user_id}/reset-password', {'tenant_id': str(self.tenant)})
        self.assertEqual(r.status_code, 200)
        self.service.reset_password.assert_called_once_with(self.token, user_id=self.user_id, tenant_id=self.tenant)

    def test_origin_fence_for_every_write(self):
        for path in ('/accounts', f'/accounts/{self.user_id}/reset-password', '/complete-setup', '/change-password', '/logout-all'):
            self.assertEqual(self.post(path, {}, {}).status_code, 403)
            self.assertEqual(self.post(path, {}, {'Origin': 'https://evil.example'}).status_code, 403)
        self.assertEqual(self.service.mock_calls, [])

    def test_reject_bad_payload_without_echo(self):
        for extra in ({'is_super_admin': 'true'}, {'employee_id': 'secret'}, {'role': False}):
            r = self.post('/accounts', {**self.payload, **extra})
            self.assertEqual(r.status_code, 400)
            self.assertNotIn('secret', r.text)
        r = self.client.post('/api/auth/complete-setup', content=b'{"setup_token":"secret","setup_token":"other","new_password":"x"}',
                             headers={**self.origin, 'Content-Type': 'application/json'})
        self.assertEqual(r.status_code, 400)
        self.assertNotIn('secret', r.text)
        self.service.create_account.assert_not_called()
        self.service.complete_setup.assert_not_called()

    def test_change_and_logout_clear_cookie(self):
        r = self.post('/change-password', {'current_password': 'old-secret', 'new_password': 'new-secret'})
        self.assertEqual(r.status_code, 204)
        self.assertIn('Max-Age=0', r.headers['set-cookie'])
        self.service.change_password.assert_called_once_with(self.token, current_password='old-secret', new_password='new-secret')
        r = self.post('/logout-all')
        self.assertEqual(r.status_code, 204)
        self.assertIn('Max-Age=0', r.headers['set-cookie'])

    def test_complete_setup_never_returns_secret_or_session(self):
        r = self.post('/complete-setup', {'setup_token': self.result['setup_token'], 'new_password': 'new-secret'})
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r.content, b'')
        self.assertNotIn('set-cookie', r.headers)
        self.service.complete_setup.assert_called_once_with(self.result['setup_token'], 'new-secret')

    def test_generic_errors(self):
        for exc, status in ((AuthenticationRequired(), 401), (AccessDenied(), 403), (AccountConflict(), 409),
                            (LoginLimited(10), 429), (LoginBusy(), 503), (ValueError('secret'), 400)):
            self.service.create_account.side_effect = exc
            r = self.post('/accounts', self.payload)
            self.assertEqual(r.status_code, status)
            self.assertNotIn('secret', r.text)
            self.assertEqual(r.headers['cache-control'], 'no-store')
        self.service.complete_setup.side_effect = InvalidSetup()
        self.assertEqual(self.post('/complete-setup', {'setup_token': 'secret', 'new_password': 'secret'}).status_code, 400)
        self.service.change_password.side_effect = WrongPassword()
        self.assertEqual(self.post('/change-password', {'current_password': 'secret', 'new_password': 'secret'}).status_code, 400)
