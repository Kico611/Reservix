"""Read-only platform overview. Aggregate counts only, no customer or credential data."""
from datetime import timedelta
from sqlalchemy import Date, cast, func, select, text
from models import Tenant, Salon, SalonChannel, WhatsAppChannel, User, Membership, Appointment, OutboundMessage
from models.platform_event import PlatformEvent
from models.channel_health import ChannelHealthState
from models.operational_alert import OperationalAlert, OperationalMonitorState
from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
from services.auth.authorization_service import AuthorizationService
from services.postgres.admin.platform_dashboard_policy import day_window, fresh, health_status, runtime_status


class PlatformDashboardService:
    def __init__(self, factory):
        self.factory = factory

    def overview(self, token, *, runtime=None, monitor_running=False):
        with self.factory.begin() as s:
            # Read-only queries; no locks on business rows.
            s.execute(text("SET LOCAL statement_timeout = '5s'"))
            AuthorizationService(s, token).require_superadmin()
            now = s.scalar(select(func.clock_timestamp()))
            days, start, end = day_window(now)
            active_salons = select(Salon.id).join(Tenant, Tenant.id == Salon.tenant_id).where(
                Salon.is_active.is_(True), Tenant.status == 'active').subquery()
            total_salons = s.scalar(select(func.count()).select_from(Salon))
            salon_ids = set(s.scalars(select(active_salons.c.id)))
            types = {}
            for sid, kind in s.execute(select(SalonChannel.salon_id, WhatsAppChannel.channel_type)
                    .join(WhatsAppChannel, WhatsAppChannel.id == SalonChannel.channel_id)
                    .join(active_salons, active_salons.c.id == SalonChannel.salon_id)
                    .where(SalonChannel.is_active.is_(True), WhatsAppChannel.status == 'active')):
                if sid in salon_ids:
                    types.setdefault(sid, set()).add(kind)
            basic = sum(v == {'shared'} for v in types.values())
            pro = sum(v == {'dedicated'} for v in types.values())
            mixed = len(types)-basic-pro
            accounts = s.scalar(select(func.count()).select_from(User).where(User.is_super_admin.is_(False), User.email.is_not(None)))
            active_accounts = s.scalar(select(func.count()).select_from(User).where(User.is_super_admin.is_(False), User.email.is_not(None), User.is_active.is_(True)))
            roles = dict(s.execute(select(Membership.role, func.count(func.distinct(Membership.user_id)))
                .join(User, User.id == Membership.user_id).where(User.is_super_admin.is_(False), User.is_active.is_(True),
                User.email.is_not(None), Membership.is_active.is_(True)).group_by(Membership.role)).all())
            day = cast(func.timezone('Europe/Sarajevo', Appointment.starts_at), Date)
            daily = dict(s.execute(select(day, func.count()).where(Appointment.starts_at >= start,
                Appointment.starts_at < end, Appointment.status.in_(('confirmed','completed','no_show'))).group_by(day)).all())
            channels = dict(s.execute(select(WhatsAppChannel.status, func.count()).group_by(WhatsAppChannel.status)).all())
            health = {'authorized':0,'unhealthy':0,'unverified':0}
            workers = {'running':0,'unverified':0,'attention':0}
            active_channels = s.execute(select(WhatsAppChannel.id, ChannelHealthState.status, ChannelHealthState.last_checked_at,
                ChannelHealthState.last_error_code).outerjoin(ChannelHealthState, ChannelHealthState.channel_id == WhatsAppChannel.id)
                .where(WhatsAppChannel.status == 'active')).all()
            for cid, status, checked, error in active_channels:
                health[health_status(status, checked, now, error)] += 1
                state = runtime_status((runtime or {}).get(str(cid)), now)
                bucket = 'running' if state == 'running' else ('unverified' if state in ('untracked','waiting','starting') else 'attention')
                workers[bucket] += 1
            blocked = s.scalar(select(func.count()).select_from(WhatsAppChannel).where(
                WhatsAppChannel.status == 'active', ChannelCircuitRepository.blocked(WhatsAppChannel.id)))
            q = OutboundMessage
            outbox = dict(s.execute(select(q.status, func.count()).where(q.status.in_(('pending','sending'))).group_by(q.status)).all())
            recent_errors = dict(s.execute(select(q.status, func.count()).where(q.status.in_(('failed','unknown')),
                q.updated_at >= now-timedelta(hours=24)).group_by(q.status)).all())
            alerts = dict(s.execute(select(OperationalAlert.severity, func.count()).where(OperationalAlert.resolved_at.is_(None))
                .group_by(OperationalAlert.severity)).all())
            monitor = s.get(OperationalMonitorState, 1)
            last_monitor = monitor.last_run_at if monitor else None
            events = s.execute(select(PlatformEvent.entity_type, PlatformEvent.action, PlatformEvent.created_at)
                .order_by(PlatformEvent.created_at.desc(), PlatformEvent.id.desc()).limit(8)).all()
            return {
                'as_of':now.isoformat(), 'timezone':'Europe/Sarajevo',
                'salons':{'total':total_salons,'active':len(salon_ids),'basic':basic,'pro':pro,'mixed':mixed,'without_active_channel':len(salon_ids)-len(types)},
                'accounts':{'total':accounts,'active':active_accounts,'owners':roles.get('owner',0),'employees':roles.get('employee',0)},
                'channels':{k:channels.get(k,0) for k in ('active','inactive','suspended')},
                'appointments':{'today':daily.get(days[-1],0),'days':[{'date':d.isoformat(),'count':daily.get(d,0)} for d in days]},
                'health':health,'workers':workers,'blocked_channels':blocked,
                'outbox':{'pending':outbox.get('pending',0),'sending':outbox.get('sending',0),'failed_24h':recent_errors.get('failed',0),'unknown_24h':recent_errors.get('unknown',0)},
                'alerts':{'warning':alerts.get('warning',0),'critical':alerts.get('critical',0),
                          'monitor_status':'running' if monitor_running and fresh(last_monitor,now,180) else ('stale' if monitor_running else 'not_running'),
                          'last_monitor_at':last_monitor.isoformat() if last_monitor else None},
                'events':[{'entity_type':kind,'action':action,'at':at.isoformat()} for kind,action,at in events],
            }
