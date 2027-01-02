# Reservix production readiness P2 — isolated rehearsal

Run from the repository root. Requires Docker Desktop / Docker Engine with Compose v2.
No production traffic, real provider credentials or existing data are needed. Do not
run these commands on the live server yet. The new Compose project is independent
of v1 and the existing `compose.postgres.dev.yml`.

1. `python deploy/prepare_production_env.py --origin https://app.example.com`
   (`app.example.com` is an example origin for local rehearsal only.) The generated
   credential files must remain private. Windows ACLs need to be checked separately;
   on Linux keep files at mode 0600. The app account owns its DB for Alembic, but is
   not a cluster administrator. DB initialization runs only on a NEW volume;
   regenerating files does not rotate an existing DB password.
2. `docker compose -f compose.production.yml config --quiet`
   Never paste the full `config` output; it can contain credentials.
3. `docker compose -f compose.production.yml build`
4. `docker compose -f compose.production.yml up -d --wait postgres`
5. `docker compose -f compose.production.yml run --rm backend python -m alembic upgrade head`
6. `docker compose -f compose.production.yml run --rm backend python -m alembic current`
7. `docker compose -f compose.production.yml up -d --wait backend web`
8. `docker compose -f compose.production.yml ps`

Smoke tests on Windows CMD:

    curl.exe -i http://127.0.0.1:8082/health/live
    curl.exe -i http://127.0.0.1:8082/health/ready
    curl.exe -i http://127.0.0.1:8082/api/auth/me
    curl.exe -I http://127.0.0.1:8082/sw.js
    curl.exe -I http://127.0.0.1:8082/superadmin/dashboard
    curl.exe -i -X POST http://127.0.0.1:8082/webhook/v2/00000000-0000-0000-0000-000000000001

Expected: 200, 200 (workers disabled), 401, 200 no-store, 200 no-store, 404.
HTTP smoke tests do not test secure-cookie login or TLS. There are no migrated
accounts. Verify HTTPS, bootstrap/migration, provider and authenticated flows later.
Do NOT disable secure cookies to make production login work over HTTP.

    docker compose -f compose.production.yml exec postgres psql -U postgres -d reservix_prod -c "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls FROM pg_roles WHERE rolname='reservix_app';"

All five privilege flags should be false. The PostgreSQL container is not exposed
on a host port; only the web port 8082 is bound to loopback. The backend needs
outbound network access for Whapi after cutover. Keep one backend process.
`docker compose ... stop` stops the stack and preserves its volume. Never use
`down -v` on real data. If a port conflict occurs, change only the new loopback port.

## Deferred to production review/cutover
- Actual DNS, HTTPS certificate, host Nginx configuration (example only), firewall.
- Runtime remains locked, no provider tokens, webhook returns 404. Only open both
  proxies after backup, migration, verification and explicit cutover.
- A real production-role migration/restore rehearsal, app authorization, retention,
  secrets rotation, dependency pinning/scanning, capacity, and external outage monitoring.
- Do not treat Docker healthchecks as proof of WhatsApp delivery or automatic
  recovery from a hung but still-running process.
