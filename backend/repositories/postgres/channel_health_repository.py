"""Atomic latest-observation upsert. Caller owns transaction."""
from datetime import datetime
from uuid import UUID
import re
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from models.channel_health import ChannelHealthState
from integrations.whatsapp.v2.whapi_channel_health import HealthObservation


class ChannelHealthRepository:
    def __init__(self, session: Session):
        self.session = session

    def get(self, channel_id: UUID):
        return self.session.get(ChannelHealthState, channel_id, populate_existing=True)

    def record(self, channel_id: UUID, observation: HealthObservation, *, checked_at: datetime) -> bool:
        if checked_at.tzinfo is None or checked_at.utcoffset() is None:
            raise ValueError("Timezone-aware checked_at required")
        code = observation.error_code
        # Never store arbitrary provider text or credentials.
        if code is not None and not (code in {
            "invalid_health_response", "channel_identity_mismatch", "invalid_health_status",
            "unrecognized_health_status", "credential_unavailable", "health_network_error",
        } or re.fullmatch(r"health_http_[1-5][0-9]{2}", code)):
            code = "health_error"
        ok = observation.authorized and observation.http_status == 200
        row = ChannelHealthState
        stmt = insert(row).values(
            channel_id=channel_id, status=observation.status.value,
            http_status=observation.http_status, last_error_code=code,
            last_checked_at=checked_at, last_success_at=checked_at if ok else None,
            last_failure_at=None if ok else checked_at,
            unhealthy_since=None if ok else checked_at,
            consecutive_failures=0 if ok else 1,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[row.channel_id],
            set_=dict(status=stmt.excluded.status, http_status=stmt.excluded.http_status,
                last_error_code=stmt.excluded.last_error_code, last_checked_at=checked_at,
                last_success_at=checked_at if ok else row.last_success_at,
                last_failure_at=row.last_failure_at if ok else checked_at,
                unhealthy_since=None if ok else func.coalesce(row.unhealthy_since, checked_at),
                consecutive_failures=0 if ok else row.consecutive_failures + 1),
            where=row.last_checked_at < checked_at,
        )
        return self.session.execute(stmt.returning(row.channel_id)).scalar_one_or_none() is not None
