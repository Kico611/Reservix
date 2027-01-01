"""Server-side authorization for future admin endpoints.

Construct from the authenticated cookie and the request's database session,
never from client-provided role or tenant claims. Keep the checked operation
in that session/transaction. Does not commit or expose an HTTP admin route.
"""
from sqlalchemy import select
from core.platform_lifecycle_lock import lifecycle_shared
from models import Tenant, Salon, Employee
from repositories.postgres.user_repository import UserRepository
from services.auth.access_policy import AccessContext, MembershipScope
from services.auth.session_service import authenticated_user


class AuthenticationRequired(Exception):
    pass


class AccessDenied(Exception):
    pass


class AuthorizationService:
    def __init__(self, session, token):
        self.session = session
        self.token = token

    def require_authenticated(self) -> AccessContext:
        user = authenticated_user(self.session, self.token)
        if user is None:
            raise AuthenticationRequired('Authentication required')
        memberships = UserRepository(self.session).list_effective_memberships(user.id)
        return AccessContext(user.id, user.is_super_admin, tuple(
            MembershipScope(m.role, m.tenant_id, m.salon_id, m.employee_id)
            for m in memberships if m.role in {'owner', 'employee'}
        ))

    def require_superadmin(self) -> AccessContext:
        principal = self.require_authenticated()
        if not principal.is_super_admin:
            raise AccessDenied('Access denied')
        return principal

    def require_tenant_management(self, tenant_id) -> AccessContext:
        principal = self.require_authenticated()
        lifecycle_shared(self.session, 'tenant', tenant_id)
        if not principal.can_manage_tenant(tenant_id) or self.session.scalar(
            select(Tenant.id).where(Tenant.id == tenant_id, Tenant.status == 'active')
        ) is None:
            raise AccessDenied('Access denied')
        return principal

    def _active_salon_query(self, tenant_id, salon_id):
        return select(Salon.id).join(Tenant, Tenant.id == Salon.tenant_id).where(
            Tenant.id == tenant_id, Tenant.status == 'active',
            Salon.id == salon_id, Salon.is_active.is_(True))

    def require_salon_management(self, tenant_id, salon_id) -> AccessContext:
        principal = self.require_authenticated()
        lifecycle_shared(self.session, 'tenant', tenant_id)
        if not principal.can_manage_tenant(tenant_id) or self.session.scalar(
            self._active_salon_query(tenant_id, salon_id)
        ) is None:
            raise AccessDenied('Access denied')
        return principal

    def require_employee_access(self, tenant_id, salon_id, employee_id) -> AccessContext:
        principal = self.require_authenticated()
        lifecycle_shared(self.session, 'tenant', tenant_id)
        if not principal.can_access_employee(tenant_id, salon_id, employee_id) or self.session.scalar(
            self._active_salon_query(tenant_id, salon_id).join(
                Employee, Employee.salon_id == Salon.id).where(
                    Employee.id == employee_id, Employee.is_active.is_(True))
        ) is None:
            raise AccessDenied('Access denied')
        return principal
