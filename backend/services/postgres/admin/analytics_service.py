"""Read-only owner-scoped, bounded business reporting in salon local time."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select, func, cast, Date, and_
from models import Appointment, Employee, Service, Salon
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.postgres.admin.dashboard_metrics import day_bounds
from services.postgres.admin.analytics_policy import report_range, summarize

class AnalyticsService:
    def __init__(self, session_factory, clock=lambda:datetime.now(timezone.utc)):
        self.factory=session_factory;self.clock=clock

    def overview(self, token, tenant_id, salon_id, period='month', first=None, last=None):
        with self.factory() as session:
            AuthorizationService(session,token).require_salon_management(tenant_id,salon_id)
            salon=session.scalar(select(Salon).where(Salon.id==salon_id,Salon.tenant_id==tenant_id,Salon.is_active.is_(True)))
            if salon is None:raise AccessDenied('Access denied')
            zone=ZoneInfo(salon.timezone);today=self.clock().astimezone(zone).date()
            first,last=report_range(today,period,first,last)
            start,end=day_bounds(first,zone)[0],day_bounds(last,zone)[1]
            scope=(Appointment.tenant_id==tenant_id,Appointment.salon_id==salon_id,Appointment.starts_at>=start,Appointment.starts_at<end)
            day=cast(func.timezone(salon.timezone,Appointment.starts_at),Date)
            fields=(day,Employee.id,Employee.name,Service.id,Service.name,Appointment.status,Appointment.source,Appointment.currency)
            stmt=select(*fields,func.count(Appointment.id),func.count(Appointment.price),func.sum(Appointment.price),
                func.sum(func.extract('epoch',Appointment.ends_at-Appointment.starts_at))).select_from(Appointment).join(
                Employee,and_(Employee.id==Appointment.employee_id,Employee.salon_id==salon_id)).join(
                Service,and_(Service.id==Appointment.service_id,Service.salon_id==salon_id)).where(*scope).group_by(*fields)
            data=summarize(session.execute(stmt.execution_options(yield_per=1000)),first,last)
            data['unique_customers']=session.scalar(select(func.count(func.distinct(Appointment.customer_id))).where(*scope))
            data.update(first=first.isoformat(),last=last.isoformat(),today=today.isoformat(),timezone=salon.timezone,currency=salon.currency)
            return data
