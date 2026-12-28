"""Local password login and revocable browser sessions.

Admission is committed before Argon2 verification. No DB connection is held
while hashing; the account is rechecked under a row lock before issuing a session.
"""
from threading import BoundedSemaphore
from sqlalchemy import delete, func, or_, select
from models import AuthSession, User
from repositories.postgres.user_repository import UserRepository
from repositories.postgres.rate_limit_repository import RateLimitRepository
from services.auth.identifiers import normalize_email
from services.auth.passwords import verify_password
from services.auth.session_policy import SESSION_LIFETIME, session_lifetime, issue_token, token_digest, login_quotas

# Fixed synthetic hash; not a user credential. Keep unknown-account work comparable.
DUMMY_HASH = '$argon2id$v=19$m=65536,t=3,p=2$e/inxiPFcoeTqAFsE8+izg$nWCfKYcJ0qL4jeLJHgzvOeSEJOlZUiIQ6acKK8c1Fuw'
_LOGIN_SLOTS = BoundedSemaphore(2)


class LoginRejected(Exception):
    pass


class LoginLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class LoginBusy(Exception):
    pass


def public_user(session, user):
    memberships = UserRepository(session).list_effective_memberships(user.id)
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name,
            "is_super_admin": user.is_super_admin,
            "memberships": [{"role": m.role, "tenant_id": str(m.tenant_id),
                             "salon_id": str(m.salon_id) if m.salon_id else None,
                             "employee_id": str(m.employee_id) if m.employee_id else None}
                            for m in memberships if m.role in {"owner", "employee"}]}


def authenticated_user(session, token):
    digest = token_digest(token)
    if digest is None:
        return None
    # An account elevated after a remembered login must not retain an old
    # privileged session beyond the normal superadmin lifetime.
    return session.scalar(select(User).join(AuthSession, AuthSession.user_id == User.id)
        .where(AuthSession.token_digest == digest, AuthSession.expires_at > func.clock_timestamp(),
               User.is_active.is_(True), User.password_hash.is_not(None),
               or_(User.is_super_admin.is_(False),
                   AuthSession.created_at > func.clock_timestamp() - SESSION_LIFETIME))
        .execution_options(populate_existing=True))


class AuthSessionService:
    def __init__(self, session_factory):
        self.factory = session_factory

    def login(self, email, password, *, remember_me=False):
        if type(remember_me) is not bool:
            raise ValueError("remember_me must be boolean")
        try:
            email = normalize_email(email)
        except ValueError:
            email = None
        if not _LOGIN_SLOTS.acquire(blocking=False):
            raise LoginBusy()
        try:
            with self.factory.begin() as session:
                delay = RateLimitRepository(session).consume(login_quotas(email))
            if delay:
                raise LoginLimited(delay)
            with self.factory() as session:
                user = UserRepository(session).get_by_email(email) if email else None
                eligible = bool(user and user.is_active and user.password_hash)
                user_id = user.id if eligible else None
                stored_hash = user.password_hash if eligible else DUMMY_HASH
            verified = verify_password(password, stored_hash)
            if not verified or user_id is None:
                raise LoginRejected()
            with self.factory.begin() as session:
                user = UserRepository(session).get_by_id(user_id, lock=True)
                if (user is None or not user.is_active or user.email != email
                        or user.password_hash != stored_hash):
                    raise LoginRejected()
                now = session.scalar(select(func.clock_timestamp()))
                # Clear this user's expired sessions; global cleanup is a later maintenance task.
                session.execute(delete(AuthSession).where(AuthSession.user_id == user_id,
                                                           AuthSession.expires_at <= now))
                token = issue_token()
                session.add(AuthSession(token_digest=token_digest(token), user_id=user_id,
                                       created_at=now, expires_at=now + session_lifetime(remember_me, user.is_super_admin)))
                result = public_user(session, user)
            return token, result
        finally:
            _LOGIN_SLOTS.release()

    def current_user(self, token):
        with self.factory() as session:
            user = authenticated_user(session, token)
            return public_user(session, user) if user is not None else None

    def logout(self, token):
        digest = token_digest(token)
        if digest is not None:
            with self.factory.begin() as session:
                session.execute(delete(AuthSession).where(AuthSession.token_digest == digest))
