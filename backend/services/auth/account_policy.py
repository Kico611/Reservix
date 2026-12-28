"""Account-management policy independent of HTTP and storage."""
from datetime import timedelta

SETUP_LIFETIME = timedelta(hours=24)
RESET_LIFETIME = timedelta(hours=1)


def may_reset_account(principal, target_id, target_superadmin, memberships, tenant_id):
    # No remote reset for superadmins. No self reset with an existing session;
    # use password change. A global reset is reserved for the platform operator.
    if target_superadmin or principal.user_id == target_id:
        return False
    if principal.is_super_admin:
        return True
    if tenant_id is None or not principal.can_manage_tenant(tenant_id):
        return False
    # Include INACTIVE and historical memberships: resetting a global identity
    # with other roles or tenants could grant access after later reactivation.
    return bool(memberships) and all(
        m.role == 'employee' and m.tenant_id == tenant_id for m in memberships
    ) and any(m.is_active for m in memberships)
