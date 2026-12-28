# Reservix v2 backend

## Layout

- `main.py`: FastAPI composition root, application lifespan and health endpoints.
- `api/`: HTTP boundary; webhook routes today, authentication and admin routes as they are implemented.
- `core/`: configuration, database, logging and shared policies.
- `models/`: SQLAlchemy schema. Keep model registration in `models/__init__.py`.
- `repositories/postgres/`: database queries and persistence; no independent commits.
- `services/postgres/booking/`: availability, booking, customer and slot-packing logic.
- `services/postgres/messaging/`: webhook processing, conversation handler, reminders and delivery reconciliation.
- `services/postgres/runtime/`: worker and scheduler execution, multi-channel orchestration.
- `services/postgres/__init__.py`: existing public service exports, retained for callers.
- `conversations/v2/`: conversation state, menus and flows.
- `integrations/whatsapp/v2/`: provider contracts, adapter, authentication and parsing.
- `messages/`: message formatting helpers.
- `alembic/`: historical schema migrations; no revisions are moved or rewritten as part of this layout.
- `scripts/`: operational and local benchmarking tools.
- `tests/unit/`, `tests/integration/postgres/`: regression suites.
- `artifacts/benchmarks/`: optional local benchmark outputs (not tracked by Git).

The layout change does not add authentication, admin endpoints or production configuration.
Add auth/admin packages as functionality is implemented; keep HTTP authorization at the
API boundary and reuse scoped service/repository operations. Do not copy reservation logic.
Keep database transactions owned by the existing service/processor/caller boundaries.

## Local verification (Windows CMD, from backend)

```cmd
python -m alembic current
python -m alembic heads
set RUN_POSTGRES_TESTS=1
python -m unittest discover -s tests/unit -v && python -m unittest discover -s tests/integration/postgres -v
```

Optional isolated benchmark (creates a new local load database):

```cmd
mkdir artifacts\benchmarks
python -m scripts.load_test --profile smoke --report artifacts/benchmarks/load_smoke.json
```


## Local account storage

See `docs/local_auth_foundation.md` for the local account migration and next steps.

## Browser authentication

See `docs/auth_sessions.md` for login, session policy and local superadmin bootstrap.

See `docs/auth_roles.md` for remembered login and scoped authorization guards.

Local authentication uses PostgreSQL, Argon2id, revocable HttpOnly cookie sessions, scoped roles and one-use setup codes. Maintenance removes expired authentication records; audit events are retained.
