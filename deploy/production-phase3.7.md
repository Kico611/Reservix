# P3.7 — final security regression gate

Only run the negative HTTP matrix on the isolated local v2 stack, with workers disabled and no live provider traffic. Never use an SSH tunnel to the real production stack. No credentials are used; test UUIDs and unknown session tokens are random. The test targets only 127.0.0.1:8082 and does not follow redirects. It does not start containers or change the database schema. It sends rejected writes with empty or synthetic bodies and valid/invalid origins. It is not a penetration test.

```cmd
python deploy/check_security_matrix.py --local-test-stack
```

The matrix discovers literal route declarations in `backend/api/admin/*_router.py` and the two auth routers. It fails on unsupported declaration forms it encounters. It is based on the local source, not independent runtime route enumeration; rebuild backend first if router code changed. All declared GETs must return 401 for no session, a random unknown session and ambiguous cookies. All declared mutations must return 403 for missing, foreign and duplicate origins, before business logic. Additional auth tests check malformed JSON, oversized requests, unsupported content type and selected mutations with correct origin but no session. Rejected API responses must have no-store and no Set-Cookie; the expected JSON error shape is checked without printing response bodies. Webhook and OpenAPI routes must remain closed at the proxy. The allowed origin is read locally from `deploy/production.env` and is never sent anywhere except the loopback service. The matrix does not test successful authenticated writes, every valid mutation without a session, arbitrary dynamically registered endpoints, full CORS policy, or live provider authentication.

## Existing regression tests (development only)

Check local `backend/.env` DATABASE_URL points to localhost `reservix_dev`, not production. Start the development Postgres container, apply migrations in development and keep the production-shaped DB separate. Run all units, then the following targeted integration tests. The existing test classes enforce local DB identity; never enable test flags in the production container.

```cmd
cd backend
set RESERVIX_ENV=development
set RUN_POSTGRES_TESTS=0
python -m unittest discover -s tests/unit -v
set RUN_POSTGRES_TESTS=1
python -m unittest discover -s tests/integration/postgres -p "test_postgres_auth*.py" -v
python -m unittest discover -s tests/integration/postgres -p test_postgres_employee_access.py -v
python -m unittest discover -s tests/integration/postgres -p test_postgres_platform_accounts.py -v
python -m unittest discover -s tests/integration/postgres -p test_postgres_workspaces.py -v
python -m unittest discover -s tests/integration/postgres -p test_postgres_calendar_edit.py -v
python -m unittest discover -s tests/integration/postgres -p test_postgres_rate_limits.py -v
python -m unittest discover -s tests/integration/postgres -p test_postgres_delivery_webhook.py -v
python -m unittest discover -s tests/integration/postgres -p test_postgres_webhook_processor.py -v
set RUN_POSTGRES_TESTS=
set RESERVIX_ENV=
cd ..
cd frontend
npm test -- --maxWorkers=2
cd ..
```

## Outstanding before live cutover

- P3.2 six-character policy retained by decision; longer unique operator password recommended.
- P3.3 four moderate dev dependency advisories not fixed; image CVE scan skipped; no claim of complete audit. Version pinning is not cryptographic hash locking.
- P3.1 real browser CSP after login and HTTPS/HSTS still pending.
- P3.5 host proxy deployment, correct real client IP and rate-limit behavior still pending.
- P3.6 real PostgreSQL CLI write operations and authenticated session recovery still pending. Never create test operators on live production.
- P4/P5 runtime correctness, full integration/load/stress, backups and cutover tests still required.
