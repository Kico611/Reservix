"""Transaction-scoped coordination for salon/tenant lifecycle changes.

Shared locks keep normal requests concurrent. Only lifecycle changes use
exclusive try-locks, and never wait for active requests to finish.
"""
from hashlib import sha256
from sqlalchemy import text


def _key(kind, entity_id):
    if kind not in {"tenant", "channel"}:
        raise ValueError("Invalid lifecycle scope")
    digest = sha256(f"reservix:platform-lifecycle:v1:{kind}:{entity_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def lifecycle_shared(session, kind, entity_id):
    session.execute(text("SELECT pg_advisory_xact_lock_shared(CAST(:key AS bigint))"),
                    {"key": _key(kind, entity_id)})


def lifecycle_try_exclusive(session, kind, entity_id):
    return bool(session.scalar(text("SELECT pg_try_advisory_xact_lock(CAST(:key AS bigint))"),
                               {"key": _key(kind, entity_id)}))
