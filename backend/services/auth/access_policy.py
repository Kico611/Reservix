"""Explicit role and scope rules. No HTTP or database dependencies."""
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class MembershipScope:
    role: str
    tenant_id: UUID
    salon_id: UUID | None = None
    employee_id: UUID | None = None


@dataclass(frozen=True)
class AccessContext:
    user_id: UUID
    is_super_admin: bool
    memberships: tuple[MembershipScope, ...]

    def can_manage_tenant(self, tenant_id: UUID) -> bool:
        return self.is_super_admin or any(
            m.role == 'owner' and m.tenant_id == tenant_id
            and m.salon_id is None and m.employee_id is None
            for m in self.memberships
        )

    def can_access_employee(self, tenant_id: UUID, salon_id: UUID, employee_id: UUID) -> bool:
        return self.can_manage_tenant(tenant_id) or any(
            m.role == 'employee' and m.tenant_id == tenant_id
            and m.salon_id == salon_id and m.employee_id == employee_id
            for m in self.memberships
        )
