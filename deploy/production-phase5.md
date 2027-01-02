# P5 — capacity, stress, recovery and soak

This suite adds test-only files. It does not change application code, migrations,
production or development Compose configuration. It uses existing benchmark stages
in `backend/scripts/load_test.py` plus a new shared-channel fixture topology.

## Safety boundary
- Local Docker context only; no DOCKER_HOST or DOCKER_CONTEXT overrides.
- Separate Compose project `reservix-v2-perf`, new volume `perf_data`, loopback
  port 55433, test role `reservix_perf` and source database `reservix_dev`.
  This is NOT the normal dev database on port 5433. A dedicated marker verifies
  server identity before creating a NEW `reservix_load_*` database per profile.
- A random dedicated password lives in `deploy/secrets/performance.env` (keep
  the directory excluded from Git). Never reuse production secrets. No `.env` edits.
- The benchmark uses ASGI in-process HTTP and fake gateways. No Uvicorn lifespan,
  provider credentials, real WhatsApp I/O, or production database. Real PG restart
  in the recovery case targets the verified test container only.
- The runner stops at the first failing profile and retains reports and databases.
  Do not run multiple P5 runners. If a crashed runner leaves `performance.lock`,
  verify no runner remains before removing the lock file manually.

## Commands (Windows CMD, repository root)

```
python deploy/run_performance_suite.py --prepare
python deploy/run_performance_suite.py --profile smoke --recovery
python deploy/run_performance_suite.py --full
```

The full suite runs smoke (including process crash and PostgreSQL restart), 10,
20, 50, 100 and stress100, with a 15-minute soak at 100 salons. To skip the
separate smoke command, use just `--full`. For a longer soak:

```
python deploy/run_performance_suite.py --profile salons100 --soak-minutes 60
```

`--full --soak-minutes 0` omits soak; `--full --soak-minutes 30` uses 30 minutes.
Do not run on the live host alongside live traffic; performance figures depend on
resources and competing processes. `--stop` stops only the test PostgreSQL container
and retains its volume. Generated databases accumulate and consume disk space.
No auto-delete, volume removal or development/production restart is implemented.

## Interpretation
- Six salons per shared number, rounded up: 100 salons use 17 channels. Each
  profile has two separate fixture datasets of that size (webhook and booking/outbox),
  plus a separate soak or recovery dataset if enabled. Tests do not represent all
  possible shared/dedicated mixes or an actual 100-salon production traffic trace.
- Webhook burst uses actual router, processor, conversation engine and PG; duplicate
  requests and DB/outbox/session counts must match. Its latency is ASGI service
  latency after acquiring the client semaphore, not network or full queue latency.
- Booking contention requires exactly one winning booking per salon and no orphan
  customers. Each salon has one synthetic employee/service and one contested slot.
- Outbox test uses real claim/dispatch logic and simulated successful provider
  responses; per-channel and provider quotas remain active. The baseline uses
  existing multi-channel `run_group` with up to eight concurrent operations. The
  soak uses actual `DynamicSupervisor` coordination at concurrency four with fake
  discovery/gateway, not the live advisory-lock wrapper or provider health probes.
- Recovery spawns a separate process, commits a claim, exits before HTTP, then
  restarts test PostgreSQL and lets a fresh worker recover the expired claim as
  `unknown`. Separately injects ambiguous provider outcome and checks peer channel
  isolation/no resend. This is not an actual Uvicorn process crash mid-HTTP and
  cannot prove exactly-once external delivery.
- Soak sends fresh synthetic users every ~10 seconds per channel, including periodic
  duplicate webhooks; drains actual outbox through fake gateway. Counts must agree.
  RSS samples are descriptive (not a formal leak detector). Default 15 minutes is
  preliminary; use longer runs to look for growth.
- Reports at `backend/artifacts/performance/<run>/summary.json`, profile JSON and
  PostgreSQL container resource samples (`*.postgres-stats.jsonl`). Python process
  CPU and RSS are measured separately; the benchmark uses the development engine pool settings and applies production statement/lock/idle transaction limits per session. No Uvicorn/Nginx/container application RAM
  is measured here. Compare same-machine results and report any competing loads.
- 3s webhook p95 is a provisional target, not a correctness pass/fail. Inspect
  p50/p95/p99, max, errors, throughput, resource samples and stage invariants.
- Host Windows results cannot establish DigitalOcean capacity. Reproduce on an
  isolated comparable machine or staging droplet before setting production limits.

## Final regression tests (separate, normal development PostgreSQL only)

```
cd backend
set RESERVIX_ENV=development
set RUN_POSTGRES_TESTS=0
python -m unittest discover -s tests/unit -v
set RUN_POSTGRES_TESTS=1
python -m unittest discover -s tests/integration/postgres -v
set RUN_POSTGRES_TESTS=
set RESERVIX_ENV=
cd ..
cd frontend
npm test -- --maxWorkers=2
cd ..
```

Confirm `backend/.env` and any shell DATABASE_URL point at the normal local
`reservix_dev` before those integration tests. Do not run a real sender alongside
synthetic integration tests. Existing integration tests cover retries, commit
failure, expired claims, lifecycle locks, session/auth and rate limits.

P5 does not close the remaining P7 HTTPS/CSP/host rate-limit/live provider checks.
