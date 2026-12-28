"""Account lifecycle with one-use password setup and atomic session revocation.

All privileged decisions use fresh DB state. No password or raw token is
persisted in the audit log. Expensive hashes run outside DB transactions.
"""
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from models import User, Employee, Membership, AuthSession, PasswordSetup, AuthAccountEvent
from repositories.postgres.user_repository import UserRepository
from repositories.postgres.rate_limit_repository import RateLimitRepository
from services.auth.authorization_service import AuthorizationService, AuthenticationRequired, AccessDenied
from services.auth.account_policy import SETUP_LIFETIME, RESET_LIFETIME, may_reset_account
from services.auth.identifiers import normalize_email
from services.auth.passwords import hash_password, verify_password
from services.auth.session_policy import issue_token, token_digest, login_quotas
from services.auth.session_service import authenticated_user, LoginBusy, LoginLimited, _LOGIN_SLOTS
from core.webhook_security import db_safe_text


class AccountConflict(Exception):
    pass


class InvalidSetup(Exception):
    pass


class WrongPassword(Exception):
    pass


def _audit(session, actor_id, target_id, action):
    session.add(AuthAccountEvent(actor_id=actor_id, target_id=target_id, action=action))


def _revoke(session, user_id):
    session.execute(delete(AuthSession).where(AuthSession.user_id == user_id))


def _lock_actor(session, token):
    auth = AuthorizationService(session, token)
    principal = auth.require_authenticated()
    # Membership changes, deactivation and password changes use this user lock.
    UserRepository(session).get_by_id(principal.user_id, lock=True)
    auth.require_authenticated()
    return auth


def _memberships(session, user_id):
    return list(session.scalars(select(Membership).where(Membership.user_id == user_id)
                                .execution_options(populate_existing=True)))


def _issue_setup(session, user, lifetime):
    # Caller holds user row lock (or has just inserted the new user).
    session.execute(delete(PasswordSetup).where(PasswordSetup.user_id == user.id))
    _revoke(session, user.id)
    user.password_hash = None
    now = session.scalar(select(func.clock_timestamp()))
    token = issue_token()
    session.add(PasswordSetup(user_id=user.id, token_digest=token_digest(token),
                              created_at=now, expires_at=now + lifetime))
    return {'user_id': str(user.id), 'setup_token': token,
            'expires_at': (now + lifetime).isoformat()}


class AuthAccountService:
    def __init__(self, session_factory):
        self.factory = session_factory

    def create_account(self, token, *, email, full_name, role, tenant_id,
                       salon_id=None, employee_id=None):
        email = normalize_email(email)
        if full_name is not None and not db_safe_text(full_name):
            raise ValueError('Invalid full name')
        if role not in {'owner', 'employee'}:
            raise ValueError('Invalid account role')
        if role == 'owner' and (salon_id is not None or employee_id is not None):
            raise ValueError('Invalid owner scope')
        if role == 'employee' and (salon_id is None or employee_id is None):
            raise ValueError('Employee scope required')
        try:
            with self.factory.begin() as session:
                auth = _lock_actor(session, token)
                if role == 'owner':
                    actor = auth.require_superadmin()
                    auth.require_tenant_management(tenant_id)
                else:
                    actor = auth.require_salon_management(tenant_id, salon_id)
                    auth.require_employee_access(tenant_id, salon_id, employee_id)
                    # Serialize competing provisioning for this employee.
                    employee = session.scalar(select(Employee).where(
                        Employee.id == employee_id, Employee.salon_id == salon_id,
                        Employee.is_active.is_(True)).with_for_update())
                    if employee is None:
                        raise AccessDenied('Access denied')
                    if session.scalar(select(Membership.id).where(
                            Membership.employee_id == employee_id).limit(1)) is not None:
                        raise AccountConflict()
                repo = UserRepository(session)
                if repo.get_by_email(email) is not None:
                    raise AccountConflict()
                user = repo.create(email=email, full_name=full_name)
                repo.assign_membership(user_id=user.id, tenant_id=tenant_id, role=role,
                                       salon_id=salon_id, employee_id=employee_id)
                result = _issue_setup(session, user, SETUP_LIFETIME)
                _audit(session, actor.user_id, user.id, 'account_created')
            return result
        except IntegrityError:
            # Includes concurrent duplicate email. No constraint contents exposed.
            raise AccountConflict() from None

    def reset_password(self, token, *, user_id, tenant_id=None):
        with self.factory.begin() as session:
            auth = _lock_actor(session, token)
            actor = auth.require_authenticated()
            if not actor.is_super_admin:
                if tenant_id is None:
                    raise AccessDenied('Access denied')
                auth.require_tenant_management(tenant_id)
            if actor.user_id == user_id:
                raise AccessDenied('Access denied')
            # Check before target lock: owner-to-owner/superadmin reset attempts
            # must not acquire each other's user locks in opposite order.
            repo = UserRepository(session)
            target = repo.get_by_id(user_id)
            if target is None or not target.is_active or not target.email or not may_reset_account(
                    actor, user_id, target.is_super_admin,
                    _memberships(session, user_id), tenant_id):
                raise AccessDenied('Access denied')
            target = repo.get_by_id(user_id, lock=True)
            if target is None or not target.is_active or not target.email or not may_reset_account(
                    actor, user_id, target.is_super_admin,
                    _memberships(session, user_id), tenant_id):
                raise AccessDenied('Access denied')
            result = _issue_setup(session, target, RESET_LIFETIME)
            _audit(session, actor.user_id, target.id, 'reset_issued')
        return result

    def _admit(self, email):
        with self.factory.begin() as session:
            delay = RateLimitRepository(session).consume(login_quotas(email))
        if delay:
            raise LoginLimited(delay)

    def complete_setup(self, setup_token, new_password):
        digest = token_digest(setup_token)
        if digest is None:
            raise InvalidSetup()
        if not _LOGIN_SLOTS.acquire(blocking=False):
            raise LoginBusy()
        try:
            with self.factory() as session:
                row = session.execute(select(User.id, User.email).join(
                    PasswordSetup, PasswordSetup.user_id == User.id).where(
                    PasswordSetup.token_digest == digest,
                    PasswordSetup.expires_at > func.clock_timestamp(),
                    User.is_active.is_(True), User.password_hash.is_(None),
                    User.is_super_admin.is_(False), User.email.is_not(None))).one_or_none()
            self._admit(row.email if row is not None else None)
            if row is None:
                raise InvalidSetup()
            hashed = hash_password(new_password)
            with self.factory.begin() as session:
                user = UserRepository(session).get_by_id(row.id, lock=True)
                setup = session.get(PasswordSetup, row.id, with_for_update=True)
                now = session.scalar(select(func.clock_timestamp()))
                if (user is None or not user.is_active or user.is_super_admin or user.email != row.email
                        or user.password_hash is not None or setup is None
                        or setup.token_digest != digest or setup.expires_at <= now):
                    raise InvalidSetup()
                user.password_hash = hashed
                session.delete(setup)
                _revoke(session, user.id)
                _audit(session, user.id, user.id, 'password_set')
        finally:
            _LOGIN_SLOTS.release()

    def change_password(self, token, current_password, new_password):
        if not _LOGIN_SLOTS.acquire(blocking=False):
            raise LoginBusy()
        try:
            with self.factory() as session:
                user = authenticated_user(session, token)
                if user is None:
                    raise AuthenticationRequired('Authentication required')
                user_id, email, old_hash = user.id, user.email, user.password_hash
            self._admit(email)
            if not verify_password(current_password, old_hash):
                raise WrongPassword()
            if current_password == new_password:
                raise ValueError('Choose a different password')
            hashed = hash_password(new_password)
            with self.factory.begin() as session:
                user = UserRepository(session).get_by_id(user_id, lock=True)
                fresh = authenticated_user(session, token)
                if user is None or fresh is None or fresh.id != user_id or fresh.password_hash != old_hash:
                    raise AuthenticationRequired('Authentication required')
                user.password_hash = hashed
                session.execute(delete(PasswordSetup).where(PasswordSetup.user_id == user_id))
                _revoke(session, user_id)
                _audit(session, user_id, user_id, 'password_changed')
        finally:
            _LOGIN_SLOTS.release()

    def revoke_all(self, token):
        with self.factory.begin() as session:
            auth = _lock_actor(session, token)
            actor = auth.require_authenticated()
            _revoke(session, actor.user_id)
            _audit(session, actor.user_id, actor.user_id, 'sessions_revoked')
