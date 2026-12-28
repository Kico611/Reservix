# Authentication roles and remembered browser sessions

Login accepts optional `remember_me` (strict JSON boolean, default false).
Normal cookie/database session expiry is 12 hours; remembered non-superadmin
sessions expire after 30 days. Absolute expiry, no silent renewal. A superadmin
always has a 12-hour cap, including when an existing long session belongs to an
account subsequently elevated to superadmin. Logout and user deactivation still
revoke sessions. This does not save passwords in the app or localStorage. The
frontend will set autocomplete and send `remember_me` from its checkbox.

`rsvx_auth_roles_01` removes the legacy salon admin membership role. It refuses
migration if ANY existing admin memberships are found, including inactive ones.
Do not automatically promote or delete them. Review and explicitly resolve them
in a separately authorized change if needed. Superadmin remains a user flag;
owner is tenant-wide and employee is scoped to an employee within a salon.

`AuthorizationService(session, token)` authenticates and queries effective
memberships in the caller's transaction. Use `require_superadmin` for global
operations, `require_tenant_management` / `require_salon_management` for owner
management, and `require_employee_access` for explicitly employee-scoped
operations. These also check active tenant/salon/employee and their relationship.
An employee cannot use a salon-wide management guard. All admin HTTP routes must
check authorization server-side and apply the same scope in queries and writes;
never trust a role or tenant selected by the browser. The API integration phase
must map AuthenticationRequired to 401, AccessDenied to 403, and use the existing
Origin fence for state-changing cookie requests. Per-operation business permissions,
transactional checks for security-sensitive concurrent writes, provisioning,
password-change revocation, global session cleanup and audit logs are not yet
implemented. No new admin endpoints are exposed in this phase.

Downgrading the role migration revokes remembered sessions longer than 12 hours.
