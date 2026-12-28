import unittest
from datetime import timedelta
from unittest.mock import Mock, patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.auth.router import create_auth_router, auth_settings
from api.auth.account_router import create_account_router
from services.auth.cookie_policy import session_cookie
from services.auth.session_policy import issue_token, COOKIE_NAME
from services.auth.authorization_service import AuthenticationRequired
from core.maintenance_policy import MaintenanceCounts


class TestAuthFinalSecurity(unittest.TestCase):
    def test_cookie_parser(self):
        token = issue_token()
        self.assertEqual(session_cookie([f'a=1; {COOKIE_NAME}={token}']), token)
        for headers in ([], [f'{COOKIE_NAME}=invalid'], [f'{COOKIE_NAME}={token}; {COOKIE_NAME}={token}'],
                        [f'{COOKIE_NAME}={token}', f'{COOKIE_NAME}={issue_token()}'], [f'{COOKIE_NAME}']):
            self.assertIsNone(session_cookie(headers))

    def test_ambiguous_cookie_not_forwarded(self):
        auth, accounts = Mock(), Mock()
        auth.current_user.return_value = None
        accounts.revoke_all.side_effect = AuthenticationRequired()
        app = FastAPI()
        origin = 'https://app.example.com'
        app.include_router(create_auth_router(auth, secure=True, origins=(origin,)))
        app.include_router(create_account_router(accounts, secure=True, origins=(origin,)))
        token = issue_token()
        headers = {'Cookie': f'{COOKIE_NAME}={token}; {COOKIE_NAME}={issue_token()}', 'Origin': origin}
        with TestClient(app, base_url=origin) as client:
            self.assertEqual(client.get('/api/auth/me', headers=headers).status_code, 401)
            auth.current_user.assert_called_once_with(None)
            self.assertEqual(client.post('/api/auth/logout-all', headers=headers).status_code, 401)
            accounts.revoke_all.assert_called_once_with(None)

    def test_insecure_nonlocal_origin_rejected(self):
        with patch.dict('os.environ', {'RESERVIX_AUTH_COOKIE_SECURE':'0', 'RESERVIX_AUTH_ORIGINS':'https://app.example.com'}):
            with self.assertRaises(ValueError):
                auth_settings()
        with patch.dict('os.environ', {'RESERVIX_AUTH_COOKIE_SECURE':'0', 'RESERVIX_AUTH_ORIGINS':'http://localhost:3000'}):
            self.assertEqual(auth_settings(), (False, ('http://localhost:3000',)))

    def test_auth_cleanup_backlog(self):
        self.assertEqual(MaintenanceCounts(auth_sessions_deleted=250).interval(250), timedelta(minutes=1))
        self.assertEqual(MaintenanceCounts(password_setups_deleted=250).interval(250), timedelta(minutes=1))
        self.assertEqual(MaintenanceCounts(auth_sessions_deleted=249, password_setups_deleted=249).interval(250), timedelta(minutes=15))
