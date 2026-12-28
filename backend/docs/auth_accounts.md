# Account provisioning and password lifecycle

This is a manual, closed registration model: no public registration and no email-based
forgot-password endpoint. Superadmin provisions owner accounts; superadmin and owners
can provision employees in active authorized salons. Employees cannot provision others.
The endpoint links a new email identity to an existing employee record. It refuses an
already-used email or employee identity, rather than attaching to an existing account.
No remote provisioning of superadmins. The existing local bootstrap is unchanged.

All write endpoints require the explicit Origin allowlist and, except complete-setup,
a valid cookie. HTTPS is required in production. Responses have Cache-Control: no-store.

| POST endpoint under /api/auth | Body | Result |
| --- | --- | --- |
| /accounts | email, role, tenant_id; optional full_name, salon_id, employee_id | 201 user_id, setup_token, expires_at |
| /accounts/{user_id}/reset-password | tenant_id for owner, {} allowed for superadmin | 200 user_id, setup_token, expires_at |
| /complete-setup | setup_token, new_password | 204; user logs in separately |
| /change-password | current_password, new_password | 204, all sessions revoked |
| /logout-all | no body | 204, all sessions revoked |

Creation codes last 24 hours; reset codes last one hour. A 256-bit random code is
returned once; its SHA-256 digest is stored. Redeeming consumes it under a user lock.
Use direct trusted delivery to the intended user. Never place a code in a URL/query,
logs, analytics, browser storage or tickets. Future email delivery must be verified and
secure; the current API is intended for manual handoff by an authorized operator.
A reset immediately clears the old password hash and revokes sessions; the user
cannot log in until they finish setup. Reissue invalidates the previous code.
Owners can reset only an employee identity exclusively associated with their tenant,
including a check of inactive/historical memberships. They cannot reset an owner,
other tenant's account, shared account or superadmin. Superadmin can reset a regular
account regardless of tenant; no remote reset of superadmins. Self-change requires
the existing password. Superadmin recovery runbook, step-up/MFA and email-based
recovery are future work, not implemented here.

Password hashing shares the existing two-slot Argon2 concurrency budget and login
rate limits. No DB transaction is held during hashing. Before applying a password
change or redemption, row-lock and revalidate the identity/credential state. All
session revocations and security audit events commit with the account mutation.
Audit rows contain actor and target UUIDs, event type and timestamp, no secrets.
Account deactivation removes outstanding codes. Future role changes, identity/email
changes and account linking must revoke affected credentials/codes as appropriate.
The current authorization model permits owners to issue employee setup codes and
therefore requires trusted owner operators. Restrict access to the audit table.

Expired setup rows and auth sessions are unusable; global bounded cleanup is part of
phase 5, along with review of session fixation, authentication error rates, security
headers, CSRF, credential recovery and actual PostgreSQL/HTTP integration. Do not
expose these routes publicly before the final security/deployment review.
