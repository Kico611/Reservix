# P4.3–P4.7 — Production reliability review

## Scope and decisions

- P4.3: preserve Outbox semantics: DB transaction combines booking/dedup/enqueue; one send per worker; claim token and 120 s lease; 30 s send timeout; expired or ambiguous sends become `unknown`; do not manually requeue unknown outcomes without provider verification. HTTP 429 retry remains off. Existing PostgreSQL tests cover provider acceptance followed by commit failure, local timeout, FIFO, SKIP LOCKED, and expired claims. Re-run them below. No changes to booking or send semantics.
- P4.4: production libpq settings add 5 s connection timeout, 30 s statement timeout, 5 s lock wait, 45 s idle-in-transaction timeout, TCP keepalives and 15 s TCP user timeout. Pool remains 5 + 10 overflow, 10 s wait and 900 s recycle for production. The checked-out supervisor guard occupies one connection. A query timeout can result in a failed request and rollback; tune from P5 evidence. Development settings unchanged. TCP timeouts are not absolute end-to-end deadlines; server/network and OS behaviour matter.
- P4.5: production startup/readiness require the image's single current Alembic head. Discovery freshness expires after 30 s (or 3x configured scan interval, whichever is greater). Production message events require an active running channel worker, fresh primary discovery, successful worker tick within 180 s and a valid supervisor lease; return 503 if unavailable. This check follows authenticated parsing and precedes process_batch; it is a snapshot, not a transaction fence. Status callbacks retain P4.1's configuration fence but are not rejected solely because the outbox worker is temporarily unhealthy (they may be needed to reconcile sends). Verify provider retry behaviour before cutover. Uvicorn request shutdown timeout is 75 s, within Compose's 120 s stop grace; background cleanup may still overrun and Docker can kill the process. Do not automatically cancel or resend an in-flight HTTP send. Docker does not restart an unhealthy but still running container. On a lost supervisor lease, inspect logs/DB, check provider state and restart the **v2** backend only; do not start a second supervisor. No auto-restart-on-unhealthy agent added.
- P4.6: production readiness now checks progress of monitor, maintenance and appointment auto-completion (180 s grace/freshness). Monitoring marks a successful observation only after its committed tick. Maintenance and completion heartbeat on successful iteration (including no work). Durable existing alert logic remains in place; an alert from an inactive channel is intentionally not silently resolved. The database may be unavailable, so logs/readiness are still necessary. No external alerting or retention changes.
- P4.7: 16 simulated channels, 2 groups, shared concurrency 4 checked in unit tests. This is not a throughput benchmark. Keep one Uvicorn worker and one dynamic supervisor, PostgreSQL isolated, 5 + 10 pool, existing PIDs limits. Do not scale replicas or change resource limits without P5. The explicit allowlist remains max 100 channel UUIDs. Start with 4 concurrent jobs; 16 channels approximately covers 100 salons at six salons/channel, excluding dedicated numbers. Test p95/p99 latency, queue lag, DB connections/locks, CPU/RAM, provider 429, scheduler fairness and restart recovery on target size. Do not use real WhatsApp recipients for stress tests.

## Local checks (Windows CMD; project root)

```cmd
cd backend
set RESERVIX_ENV=development
set RUN_POSTGRES_TESTS=0
python -m unittest discover -s tests/unit -p test_production_reliability.py -v
python -m unittest discover -s tests/unit -p "test_dynamic*.py" -v
python -m unittest discover -s tests/unit -p "test_*webhook*.py" -v
python -m unittest discover -s tests/unit -v
```

Only with a verified local `reservix_dev` database and current migrations:

```cmd
set RUN_POSTGRES_TESTS=1
python -m unittest discover -s tests/integration/postgres -p "test_postgres_outbox*.py" -v
python -m unittest discover -s tests/integration/postgres -p "test_postgres_*reconciliation*.py" -v
python -m unittest discover -s tests/integration/postgres -p "test_postgres_dynamic_supervisor_lease.py" -v
python -m unittest discover -s tests/integration/postgres -p "test_postgres_operational_monitoring.py" -v
python -m unittest discover -s tests/integration/postgres -p "test_postgres_database_maintenance.py" -v
python -m unittest discover -s tests/integration/postgres -p "test_postgres_concurrency.py" -v
set RUN_POSTGRES_TESTS=
set RESERVIX_ENV=
cd ..
```

Isolated local production stack, schedulers and webhook ingress still locked:

```cmd
docker compose -f compose.production.yml config --quiet
docker compose -f compose.production.yml build backend
docker compose -f compose.production.yml up -d --wait backend web
docker compose -f compose.production.yml exec backend python -m alembic current
python deploy/check_container_hardening.py
python deploy/check_security_headers.py
python deploy/check_security_matrix.py --local-test-stack
```

Confirm DB session settings without printing the DSN:

```cmd
docker compose -f compose.production.yml exec -T backend python -c "from core.database import engine; from sqlalchemy import text; c=engine.connect(); print({k:c.scalar(text('SHOW '+k)) for k in ('statement_timeout','lock_timeout','idle_in_transaction_session_timeout')}); c.close(); engine.dispose()"
```

Expect 30s, 5s and 45s respectively. Never deliberately break the live v1 or a real provider connection. P5 must exercise active workers, loss/recovery and real PostgreSQL with mock provider before cutover. P6/P7 still need backups/restore, migration, HTTPS, host rate limits, browser CSP, live provider and operator recovery verification. Skipped Docker CVE scan, four moderate dev npm findings, and retained 6-character password policy remain accepted/unresolved security items.
