"""Session and login policy, independent of the database and HTTP transport."""
import hashlib
import re
import secrets
from datetime import timedelta
from core.rate_limit_policy import Quota

SESSION_LIFETIME = timedelta(hours=12)
REMEMBER_LIFETIME = timedelta(days=30)
COOKIE_NAME = "reservix_session"


def session_lifetime(remember_me: bool, is_super_admin: bool):
    if type(remember_me) is not bool:
        raise ValueError("remember_me must be boolean")
    return REMEMBER_LIFETIME if remember_me and not is_super_admin else SESSION_LIFETIME


def issue_token():
    return secrets.token_urlsafe(32)


def token_digest(token):
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def login_quotas(email):
    subject = hashlib.sha256((email or "invalid").encode("utf-8")).hexdigest()
    return (Quota("auth_login_global", "login", 60), Quota("auth_login_email", subject, 5))
