"""Read operational signals and synchronize only explicitly evaluated alerts."""
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import bindparam, select, text, update, Uuid
from sqlalchemy.dialects.postgresql import insert
from core.monitoring_policy import (channel_findings, maintenance_findings,
    HEALTH_CODES, OUTBOX_CODES, MAINTENANCE_CODES)
from models.operational_alert import OperationalAlert
from models.database_maintenance_state import DatabaseMaintenanceState

# Single aggregate for the configured channels. No payloads or recipients selected.
SNAPSHOT = text('''
WITH stats AS (
 SELECT channel_id,
 count(*) FILTER (WHERE status = 'pending' AND available_at <= :now AND created_at <= :pending_before) AS pending_overdue,
 count(*) FILTER (WHERE status = 'sending' AND lease_expires_at <= :now) AS stale_claims,
 count(*) FILTER (WHERE status = 'unknown') AS unknown_count,
 count(*) FILTER (WHERE status = 'failed' AND updated_at >= :failure_since) AS recent_failures
 FROM outbound_messages
 WHERE channel_id IN :ids AND (status IN ('pending','sending','unknown') OR (status = 'failed' AND updated_at >= :failure_since))
 GROUP BY channel_id
)
SELECT c.id, h.last_checked_at, s.next_check_at, i.id AS incident_id,
 i.intervention_required, b.reason AS circuit_reason, b.blocked_until,
 coalesce(o.pending_overdue, 0) AS pending_overdue,
 coalesce(o.stale_claims, 0) AS stale_claims,
 coalesce(o.unknown_count, 0) AS unknown_count,
 coalesce(o.recent_failures, 0) AS recent_failures
FROM whatsapp_channels c
LEFT JOIN channel_health_states h ON h.channel_id = c.id
LEFT JOIN channel_health_schedules s ON s.channel_id = c.id
LEFT JOIN channel_health_incidents i ON i.channel_id = c.id AND i.closed_at IS NULL
LEFT JOIN channel_circuits b ON b.channel_id = c.id
LEFT JOIN stats o ON o.channel_id = c.id
WHERE c.id IN :ids AND c.status = 'active' AND c.provider = 'whapi'
ORDER BY c.id
''').bindparams(bindparam('ids', expanding=True, type_=Uuid()))


class MonitoringRepository:
    def __init__(self, session):
        self.session = session

    def sync_scope(self, *, channel_id, evaluated, findings, now):
        scope = str(channel_id) if channel_id is not None else 'database'
        evaluated = frozenset(evaluated)
        found = {f.code: f for f in findings}
        if len(found) != len(findings) or not found.keys() <= evaluated:
            raise ValueError('Invalid alert findings')
        row = OperationalAlert
        for code, f in sorted(found.items()):
            stmt = insert(row).values(id=uuid4(), scope=scope, channel_id=channel_id,
                code=code, severity=f.severity, intervention_required=f.intervention_required,
                metric=f.metric, observation_count=1, opened_at=now, last_seen_at=now)
            stmt = stmt.on_conflict_do_update(index_elements=[row.scope, row.code],
                index_where=row.resolved_at.is_(None),
                set_={'severity': stmt.excluded.severity, 'intervention_required': stmt.excluded.intervention_required,
                      'metric': stmt.excluded.metric, 'last_seen_at': now,
                      'observation_count': row.observation_count + 1},
                where=row.last_seen_at <= now)
            self.session.execute(stmt)
        missing = evaluated - found.keys()
        if missing:
            self.session.execute(update(row).where(row.scope == scope, row.code.in_(missing),
                row.resolved_at.is_(None), row.last_seen_at <= now).values(resolved_at=now))

    def observe(self, *, channel_ids, health, outbox, maintenance, now):
        evaluated = (HEALTH_CODES if health else frozenset()) | (OUTBOX_CODES if outbox else frozenset())
        if channel_ids and evaluated:
            rows = self.session.execute(SNAPSHOT, dict(ids=list(channel_ids), now=now,
                pending_before=now-timedelta(minutes=2), failure_since=now-timedelta(minutes=15))).mappings()
            for row in rows:
                self.sync_scope(channel_id=row['id'], evaluated=evaluated,
                    findings=channel_findings(row, now=now, health=health, outbox=outbox), now=now)
        if maintenance:
            due = self.session.scalar(select(DatabaseMaintenanceState.next_run_at).where(DatabaseMaintenanceState.id == 1))
            self.sync_scope(channel_id=None, evaluated=MAINTENANCE_CODES,
                findings=maintenance_findings(next_run_at=due, now=now), now=now)
