# Reservix v2

WhatsApp appointment booking for salons. This branch develops the replacement
backend independently of the existing v1 production system.

## Current scope

- FastAPI and PostgreSQL (SQLAlchemy, psycopg, Alembic).
- Multi-tenant salons, employees, services, working hours and appointments.
- Shared (Basic) and dedicated (Pro) WhatsApp channels; natural-language time
  selection, interactive menus, booking, viewing and cancellation.
- Transactional outbox, inbound webhook deduplication, appointment overlap
  constraints, and opt-in Pro reminders.
- Single explicitly configured sandbox outbound worker for now. Production
  multi-channel dispatch, delivery receipts, monitoring and load tests are pending.
- Existing React frontend is still the v1 implementation; admin REST API and
  local authentication endpoints for v2 are pending. Do not connect it to v2 yet.
- `website/` contains the independent marketing website.

## Layout

```text
backend/
  api/                     FastAPI webhook router
  conversations/v2/        conversation state and time selection
  core/                    configuration and database
  integrations/whatsapp/   provider adapters and webhook validation
  messages/                message formatting
  models/                  SQLAlchemy models
  repositories/postgres/   persistence
  services/postgres/       booking, outbox and reminders
  alembic/                 database migrations
  scripts/                 local sandbox utilities
  tests/                   unit and PostgreSQL integration tests
frontend/                  existing React dashboard (v1)
website/                   marketing site
compose.postgres.dev.yml   local PostgreSQL only
```

## Local development

Use Python 3.13, Git and Docker Compose. Commands below are for Windows CMD
and start from the `reservix-v2` worktree. Do not point v2 at the v1 database,
production phone number, or production webhook.

1. Create `backend/.env` from `backend/.env.example` **only if it does not already
   exist**. Keep real tokens and webhook secrets outside Git. The example uses
   local-only credentials and disables outbound sending and reminders.
2. Start the isolated PostgreSQL development service:

   ```cmd
   docker compose --env-file backend/.env -f compose.postgres.dev.yml up -d
   cd backend
   python -m pip install -r requirements.txt
   python -c "from core.database import engine; from sqlalchemy import text; assert engine.url.host in ('localhost','127.0.0.1','::1'); c=engine.connect(); assert c.execute(text('SELECT current_database()')).scalar_one() == 'reservix_dev'; c.close(); print('Development DB OK')"
   python -m alembic upgrade head
   python -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```

Health endpoints: `/health/live`, `/health/ready`. The authenticated provider
webhook is `POST /webhook/v2/{channel_id}` (internal channel UUID). The request
must carry the correct `X-Reservix-Webhook-Secret` and provider channel ID.

For a sandbox, inspect `python -m scripts.seed_sandbox --help` from `backend/`.
Configure the database channel credential reference, its corresponding
`RESERVIX_WHATSAPP_*` environment variable, and `RESERVIX_WEBHOOK_SECRET_<UUIDHEX>`.
Only enable `RESERVIX_OUTBOX_ENABLED=1` with an explicitly selected test channel.
`RESERVIX_REMINDERS_ENABLED=1` additionally requires the sandbox worker and
eligible, opted-in dedicated salon settings. Do not enable reminders on a
channel with real customer bookings during development.

## Tests

From `backend/`, with the local development database and migrations ready:

```cmd
set RUN_POSTGRES_TESTS=1
python -m unittest discover -s tests -v
set RUN_POSTGRES_TESTS=
```

PostgreSQL integration tests are intentionally opt-in. Never run them against
production. A passing suite does not establish production capacity.

## Container build (not deployment)

From the repository root:

```cmd
docker build -t reservix-v2:local ./backend
```

The image excludes local secrets, tests and helper scripts, runs as a non-root
user, and contains migrations. Supply runtime credentials externally; do not
bake them into the image. The old root v1 Compose file has been removed from
this branch to prevent accidental reuse of the v1 container name and port.
A separate v2 production Compose configuration, migration and deployment plan
will be prepared and tested later. The existing local PostgreSQL Compose file
is unchanged. No automatic migrations are performed on app startup.
