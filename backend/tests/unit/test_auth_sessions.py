import unittest
from unittest.mock import Mock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.auth.router import create_auth_router, MAX_LOGIN_BODY
from services.auth.session_policy import issue_token, token_digest, COOKIE_NAME, login_quotas
from services.auth.session_service import LoginRejected, LoginLimited, LoginBusy


class TestAuthSessions(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        self.token = issue_token()
        self.service.login.return_value = (self.token, {"id": "test", "is_super_admin": False, "memberships": []})
        self.service.current_user.return_value = {"id": "test"}
        self.origin = {"Origin": "https://app.example.com"}
        app = FastAPI()
        app.include_router(create_auth_router(self.service, secure=True, origins=("https://app.example.com",)))
        self.client = TestClient(app, base_url="https://app.example.com")
        self.addCleanup(self.client.close)
        self.payload = {"email": "test@example.com", "password": "synthetic password 123"}

    def login(self, **kwargs):
        return self.client.post("/api/auth/login", json=self.payload, headers=self.origin, **kwargs)

    def test_token_and_quota_policy(self):
        self.assertNotEqual(self.token, issue_token())
        self.assertEqual(len(token_digest(self.token)), 64)
        self.assertIsNone(token_digest("bad"))
        quotas = login_quotas("test@example.com")
        self.assertEqual([q.limit for q in quotas], [60, 5])
        self.assertNotIn("test@example.com", quotas[1].subject)

    def test_login_cookie_and_me(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        cookie = response.headers["set-cookie"].lower()
        for flag in ("httponly", "secure", "samesite=strict", "max-age=43200"):
            self.assertIn(flag, cookie)
        self.assertNotIn(self.token, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
        self.service.current_user.assert_called_once_with(self.token)

    def test_remember_me_and_superadmin_cookie(self):
        self.payload["remember_me"] = True
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn("Max-Age=2592000", response.headers["set-cookie"])
        self.service.login.assert_called_with(self.payload["email"], self.payload["password"], remember_me=True)
        self.service.login.return_value = (self.token, {"id": "test", "is_super_admin": True, "memberships": []})
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn("Max-Age=43200", response.headers["set-cookie"])

    def test_remember_me_requires_boolean(self):
        for value in ("true", 1, None, [], {}):
            self.payload["remember_me"] = value
            self.assertEqual(self.login().status_code, 400)
        self.service.login.assert_not_called()

    def test_origin_required_for_login_and_logout(self):
        for headers in ({}, {"Origin": "https://evil.example"}):
            self.assertEqual(self.client.post("/api/auth/login", json=self.payload, headers=headers).status_code, 403)
            self.assertEqual(self.client.post("/api/auth/logout", headers=headers).status_code, 403)
        self.service.login.assert_not_called()
        self.service.logout.assert_not_called()

    def test_logout_removes_cookie(self):
        self.login()
        response = self.client.post("/api/auth/logout", headers=self.origin)
        self.assertEqual(response.status_code, 204)
        self.assertIn("Max-Age=0", response.headers["set-cookie"])
        self.service.logout.assert_called_once_with(self.token)

    def test_generic_login_errors(self):
        for exc, code in ((LoginRejected(), 401), (LoginLimited(17), 429), (LoginBusy(), 503)):
            self.service.login.side_effect = exc
            response = self.login()
            self.assertEqual(response.status_code, code)
            self.assertNotIn(self.payload["password"], response.text)
            self.assertNotIn("set-cookie", response.headers)
            if code == 429:
                self.assertEqual(response.headers["retry-after"], "17")

    def test_invalid_and_large_body(self):
        headers = {**self.origin, "Content-Type": "application/json"}
        for body, code in ((b'{"email":"a","email":"b","password":"secret"}', 400),
                           (b'x' * (MAX_LOGIN_BODY+1), 413), (b'{"password":"secret"}', 400)):
            response = self.client.post("/api/auth/login", content=body, headers=headers)
            self.assertEqual(response.status_code, code)
            self.assertNotIn("secret", response.text)
        self.service.login.assert_not_called()

    def test_unauthenticated_me(self):
        self.service.current_user.return_value = None
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
