"""Superadmin account directory and global account status, no membership edits."""
from sqlalchemy import select, func
from models import User, Membership, Tenant, Salon, Employee, PasswordSetup
from repositories.postgres.user_repository import UserRepository
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.auth.account_service import _lock_actor
from services.postgres.admin.platform_salons import audit, PlatformConflict, PlatformNotFound


def snapshot(user):
    return dict(id=str(user.id), email=user.email, full_name=user.full_name,
                is_super_admin=user.is_super_admin, is_active=user.is_active,
                password_set=user.password_hash is not None,
                version=user.updated_at.isoformat())


class PlatformAccountService:
    def __init__(self, factory):
        self.factory = factory

    def list_all(self, token):
        with self.factory() as session:
            AuthorizationService(session, token).require_superadmin()
            rows = {str(u.id): dict(snapshot(u), memberships=[], setup_pending=False)
                    for u in session.scalars(select(User).order_by(User.email, User.id))}
            for uid in session.scalars(select(PasswordSetup.user_id).where(
                    PasswordSetup.expires_at > func.clock_timestamp())):
                if str(uid) in rows:
                    rows[str(uid)]['setup_pending'] = True
            for m, t, s, e in session.execute(select(Membership, Tenant, Salon, Employee)
                    .join(Tenant, Tenant.id == Membership.tenant_id)
                    .outerjoin(Salon, Salon.id == Membership.salon_id)
                    .outerjoin(Employee, Employee.id == Membership.employee_id)
                    .order_by(Tenant.name, Salon.name, Membership.id)):
                row = rows.get(str(m.user_id))
                if row is None:
                    continue
                effective = bool(row['is_active'] and m.is_active and t.status == 'active'
                                 and (m.salon_id is None or (s is not None and s.is_active))
                                 and (m.employee_id is None or (e is not None and e.is_active)))
                row['memberships'].append(dict(role=m.role, tenant_id=str(t.id), tenant_name=t.name,
                    salon_name=s.name if s else None, employee_name=e.name if e else None,
                    is_active=m.is_active, effective=effective))
            tenants = [dict(id=str(t.id), name=t.name) for t in session.scalars(
                select(Tenant).where(Tenant.status == 'active').order_by(Tenant.name, Tenant.id))]
            return dict(accounts=list(rows.values()), tenants=tenants)

    def set_status(self, token, user_id, data):
        if data['status'] not in ('active', 'inactive'):
            raise ValueError('Invalid account status')
        active = data['status'] == 'active'
        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_superadmin()
            repo = UserRepository(session)
            user = repo.get_by_id(user_id)
            if user is None:
                raise PlatformNotFound()
            if user.is_super_admin or actor.user_id == user.id or not user.email:
                raise AccessDenied('Access denied')
            user = repo.get_by_id(user_id, lock=True)
            if user is None or user.is_super_admin or not user.email:
                raise AccessDenied('Access denied')
            if snapshot(user)['version'] != data['version']:
                raise PlatformConflict()
            if user.is_active != active:
                repo.set_active(user.id, active)
                user.updated_at = session.scalar(select(func.clock_timestamp()))
                session.flush()
                audit(session, actor, 'user', user.id, 'account_activated' if active else 'account_deactivated')
            return snapshot(user)
