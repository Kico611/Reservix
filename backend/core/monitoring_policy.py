"""Pure, deterministic operational alert rules. No personal data."""
from dataclasses import dataclass
from datetime import datetime, timedelta

HEALTH_CODES = frozenset({'health_missing', 'health_overdue', 'health_incident'})
OUTBOX_CODES = frozenset({'circuit_open', 'outbox_pending_overdue', 'outbox_stale_claim',
                         'outbox_unknown', 'outbox_failure_burst'})
MAINTENANCE_CODES = frozenset({'maintenance_overdue'})

@dataclass(frozen=True)
class Finding:
    code: str
    severity: str = 'warning'
    intervention_required: bool = False
    metric: int = 1


def channel_findings(row, *, now, health, outbox):
    findings = []
    if health:
        if row['last_checked_at'] is None:
            findings.append(Finding('health_missing'))
        elif (row['last_checked_at'] < now - timedelta(minutes=10)
              or (row['next_check_at'] is not None and row['next_check_at'] < now - timedelta(minutes=3))):
            findings.append(Finding('health_overdue', 'critical', True))
        if row['incident_id'] is not None:
            intervention = bool(row['intervention_required'])
            findings.append(Finding('health_incident', 'critical' if intervention else 'warning', intervention))
    if outbox:
        if row['circuit_reason'] is not None and (row['blocked_until'] is None or row['blocked_until'] > now):
            manual = row['blocked_until'] is None
            findings.append(Finding('circuit_open', 'critical' if manual else 'warning', manual))
        for key, code, severity, intervention in (
            ('pending_overdue', 'outbox_pending_overdue', 'warning', False),
            ('stale_claims', 'outbox_stale_claim', 'critical', True),
            ('unknown_count', 'outbox_unknown', 'critical', True),
            ('recent_failures', 'outbox_failure_burst', 'warning', False),
        ):
            count = row[key]
            if count >= (5 if key == 'recent_failures' else 1):
                findings.append(Finding(code, severity, intervention, count))
    return findings


def maintenance_findings(*, next_run_at, now):
    if next_run_at is None or next_run_at < now - timedelta(minutes=5):
        return [Finding('maintenance_overdue', 'critical', True)]
    return []
