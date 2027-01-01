"""Read-only operational overview. No payloads, recipients or credentials."""
from datetime import timedelta
from sqlalchemy import func, select, text
from models import WhatsAppChannel, ChannelHealthState, ChannelHealthSchedule, ChannelHealthIncident, ChannelCircuit, OutboundMessage, OperationalAlert, OperationalMonitorState
from services.auth.authorization_service import AuthorizationService
from services.postgres.admin.platform_dashboard_policy import fresh, health_status

JOB_MAX_AGE = {'outbox': 60, 'health': 90, 'reminders': 180, 'reconciliation': 180}


def job_view(job, now, kind):
    if not job:
        return {'status': 'untracked', 'last_tick_at': None}
    status = job.get('status', 'untracked')
    last = job.get('last_tick_at')
    if status == 'running' and not fresh(last, now, JOB_MAX_AGE[kind]):
        status = 'stale'
    return {'status': status, 'last_tick_at': last}


def iso(value):
    return value.isoformat() if value is not None else None


def monitor_view(state, now, running):
    last = state.last_run_at if state else None
    return {'status': ('running' if fresh(last, now, 180) else 'stale') if running else 'not_running',
            'last_run_at': iso(last), 'run_count': state.run_count if state else 0}


class PlatformMonitoringService:
    def __init__(self, factory):
        self.factory = factory

    def overview(self, token, *, runtime=None, monitor_running=False, scope=()):
        with self.factory.begin() as s:
            s.execute(text("SET LOCAL statement_timeout = '5s'"))
            AuthorizationService(s, token).require_superadmin()
            now = s.scalar(select(func.clock_timestamp()))
            monitor = monitor_view(s.get(OperationalMonitorState, 1), now, monitor_running)
            scope = set(scope)
            O = OutboundMessage
            stats = {r.channel_id: dict(pending=r.pending, sending=r.sending, overdue=r.overdue, stale=r.stale,
                unknown=r.unknown, failed_24h=r.failed, sent_24h=r.sent) for r in s.execute(select(O.channel_id,
                func.count().filter(O.status == 'pending').label('pending'),
                func.count().filter(O.status == 'sending').label('sending'),
                func.count().filter(O.status == 'pending', O.available_at <= now, O.created_at <= now-timedelta(minutes=2)).label('overdue'),
                func.count().filter(O.status == 'sending', O.lease_expires_at <= now).label('stale'),
                func.count().filter(O.status == 'unknown').label('unknown'),
                func.count().filter(O.status == 'failed', O.updated_at >= now-timedelta(days=1)).label('failed'),
                func.count().filter(O.status == 'sent', O.sent_at >= now-timedelta(days=1)).label('sent'))
                .where((O.status.in_(('pending','sending','unknown'))) | (O.updated_at >= now-timedelta(days=1)))
                .group_by(O.channel_id))}
            rows = s.execute(select(WhatsAppChannel, ChannelHealthState, ChannelHealthSchedule, ChannelCircuit, ChannelHealthIncident)
                .outerjoin(ChannelHealthState, ChannelHealthState.channel_id == WhatsAppChannel.id)
                .outerjoin(ChannelHealthSchedule, ChannelHealthSchedule.channel_id == WhatsAppChannel.id)
                .outerjoin(ChannelCircuit, ChannelCircuit.channel_id == WhatsAppChannel.id)
                .outerjoin(ChannelHealthIncident, (ChannelHealthIncident.channel_id == WhatsAppChannel.id) & ChannelHealthIncident.closed_at.is_(None))
                .order_by(WhatsAppChannel.name, WhatsAppChannel.id))
            channels = []
            for c, h, schedule, circuit, incident in rows:
                key = str(c.id)
                live = (runtime or {}).get(key, {})
                jobs = {'outbox': job_view(live, now, 'outbox')}
                jobs.update({k: job_view((live.get('schedulers') or {}).get(k), now, k) for k in JOB_MAX_AGE if k != 'outbox'})
                blocked = bool(circuit and (circuit.blocked_until is None or circuit.blocked_until > now))
                channels.append(dict(id=key, name=c.name, status=c.status, provider=c.provider, channel_type=c.channel_type,
                    monitored=key in scope and c.status == 'active' and c.provider == 'whapi',
                    health=dict(status=health_status(h.status, h.last_checked_at, now, h.last_error_code) if h else 'unverified',
                        provider_status=h.status if h else None, checked_at=iso(h.last_checked_at) if h else None,
                        next_check_at=iso(schedule.next_check_at) if schedule else None,
                        consecutive_failures=h.consecutive_failures if h else 0),
                    circuit=dict(blocked=blocked, reason=circuit.reason if blocked else None,
                        blocked_until=iso(circuit.blocked_until) if blocked else None),
                    health_hold=dict(open=incident is not None, intervention_required=bool(incident and incident.intervention_required)),
                    jobs=jobs, queue=stats.get(c.id, dict.fromkeys(('pending','sending','overdue','stale','unknown','failed_24h','sent_24h'),0))))
            return dict(as_of=iso(now), monitor=monitor, channels=channels)

    def incidents(self, token, *, state='open', severity='all', offset=0, limit=50, monitor_running=False, scope=()):
        if state not in ('open','resolved','all') or severity not in ('all','critical','warning') or not 0 <= offset <= 100000 or not 1 <= limit <= 100:
            raise ValueError('Invalid incident filter')
        with self.factory.begin() as s:
            s.execute(text("SET LOCAL statement_timeout = '5s'"))
            AuthorizationService(s, token).require_superadmin()
            now = s.scalar(select(func.clock_timestamp()))
            A = OperationalAlert
            predicates = []
            if state == 'open': predicates.append(A.resolved_at.is_(None))
            if state == 'resolved': predicates.append(A.resolved_at.is_not(None))
            if severity != 'all': predicates.append(A.severity == severity)
            counts = dict(s.execute(select(A.severity,func.count()).where(A.resolved_at.is_(None)).group_by(A.severity)).all())
            total = s.scalar(select(func.count()).select_from(A).where(*predicates))
            items = []
            for a, name, status in s.execute(select(A, WhatsAppChannel.name, WhatsAppChannel.status)
                .outerjoin(WhatsAppChannel, WhatsAppChannel.id == A.channel_id).where(*predicates)
                .order_by(A.last_seen_at.desc(), A.id.desc()).offset(offset).limit(limit)):
                items.append(dict(id=str(a.id), channel_name=name, channel_status=status,
                    scope_monitored=(str(a.channel_id) in scope and status == 'active') if a.channel_id else None,
                    code=a.code, severity=a.severity, intervention_required=a.intervention_required,
                    metric=a.metric, observation_count=a.observation_count, opened_at=iso(a.opened_at),
                    last_seen_at=iso(a.last_seen_at), resolved_at=iso(a.resolved_at)))
            return dict(as_of=iso(now), monitor=monitor_view(s.get(OperationalMonitorState,1),now,monitor_running),
                counts={'critical':counts.get('critical',0),'warning':counts.get('warning',0)}, total=total, offset=offset, limit=limit, items=items)
