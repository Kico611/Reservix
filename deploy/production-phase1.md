# Reservix production readiness — P1

This is configuration code only. It does not provision a database, run migrations,
connect to Whapi, or deploy anything. Existing development .env and compose are unchanged.

## Selected topology for subsequent phases
- Separate Docker Compose project, internal service hostname `postgres`.
- Separate PostgreSQL database `reservix_prod`; role `reservix_app`, without superuser,
  create-role, create-database, replication or bypass-RLS privileges.
- Database-owner role and credentials must be provisioned explicitly in P2 (the app role
  may own its own database/schema for Alembic; it must not be a cluster administrator).
- One backend process, dynamic supervisor only when message sending is enabled.
- One HTTPS app origin, shared by browser frontend and API (reverse proxy in P2).
- Do not connect the real provider or expose the new backend before migration/cutover.

## Before deployment
Copy the example to a protected environment file (not tracked), choose the actual app
HTTPS origin and generate a dedicated database password. URL-encode it in DATABASE_URL
if needed. The example contains invalid placeholders on purpose. Never set production
variables in the developer CMD when running integration/load tests. Production runtime
is initially locked; only unlock it after the migrated data, channel IDs, credentials,
webhook routing, backup and rollback plan have all been verified. The lock disables
background schedulers, not HTTP endpoints: keep the new service private until cutover.

P2 will provide Compose, database provisioning, TLS/reverse proxy and staging smoke
tests; then security review, migration rehearsal, load tests, backup/restore and cutover.
