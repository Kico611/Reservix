"""Read-only, explicitly scoped dashboard. No provider calls or mutations."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from sqlalchemy import select, and_
from models import Appointment, Customer, Employee, Salon, Service, WorkingHours, ScheduleOverride, TimeBlock
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.postgres.admin.dashboard_metrics import day_bounds, working_intervals, capacity
from services.postgres.booking.publication_policy import published_weeks, allows_day


class DashboardService:
    def __init__(self, session_factory, clock=lambda: datetime.now(timezone.utc)):
        self.factory = session_factory
        self.clock = clock

    def overview(self, token, tenant_id, salon_id, employee_id=None):
        with self.factory() as session:
            auth = AuthorizationService(session, token)
            if employee_id is None:
                auth.require_salon_management(tenant_id, salon_id)
            else:
                auth.require_employee_access(tenant_id, salon_id, employee_id)
            salon = session.scalar(select(Salon).where(Salon.id == salon_id, Salon.tenant_id == tenant_id, Salon.is_active.is_(True)))
            if salon is None:
                raise AccessDenied('Access denied')
            now = self.clock().astimezone(timezone.utc)
            zone = ZoneInfo(salon.timezone)
            day = now.astimezone(zone).date()
            start, end = day_bounds(day, zone)
            next_week=day+timedelta(days=7)
            published=published_weeks(session,tenant_id,salon_id,day,next_week)
            scope = [Appointment.tenant_id == tenant_id, Appointment.salon_id == salon_id]
            employee_scope = [Employee.salon_id == salon_id, Employee.is_active.is_(True)]
            if employee_id is not None:
                scope.append(Appointment.employee_id == employee_id)
                employee_scope.append(Employee.id == employee_id)
            active = list(session.scalars(select(Employee).where(*employee_scope)))
            rows = list(session.scalars(select(Appointment).where(*scope,
                Appointment.starts_at < end, Appointment.ends_at > start)))
            today = [a for a in rows if start <= a.starts_at < end]
            remaining_appointments = sum(
                    1 for a in today
                    if a.status == 'confirmed' and a.starts_at >= now
                )
            counts = {status: 0 for status in ('confirmed', 'completed', 'cancelled', 'no_show')}
            amounts = defaultdict(Decimal)
            unpriced = 0
            for a in today:
                counts[a.status] += 1
                if employee_id is None and a.status in ('confirmed', 'completed'):
                    if a.price is None:
                        unpriced += 1
                    else:
                        amounts[a.currency] += a.price
            by_worker = defaultdict(list)
            for a in rows:
                if a.status in ('confirmed', 'completed'):
                    by_worker[a.employee_id].append((a.starts_at, a.ends_at))
            weekly, overrides, blocks = defaultdict(list), {}, defaultdict(list)
            ids = [e.id for e in active]
            if ids:
                for row in session.scalars(select(WorkingHours).where(WorkingHours.employee_id.in_(ids), WorkingHours.day_of_week == day.weekday())):
                    weekly[row.employee_id].append(row)
                for row in session.scalars(select(ScheduleOverride).where(ScheduleOverride.employee_id.in_(ids), ScheduleOverride.date == day)):
                    overrides[row.employee_id] = row
                for row in session.scalars(select(TimeBlock).where(TimeBlock.employee_id.in_(ids), TimeBlock.starts_at < end, TimeBlock.ends_at > start)):
                    blocks[row.employee_id].append((row.starts_at, row.ends_at))
            total = busy = remaining = 0
            for e in active:
                work = working_intervals(day, zone, weekly[e.id], overrides.get(e.id))
                t, b, r = capacity(work, blocks[e.id], by_worker[e.id], now)
                total += t; busy += b; remaining += r
            query = select(Appointment, Employee.name, Service.name, Customer.full_name).select_from(Appointment).join(
                Employee, and_(Employee.id == Appointment.employee_id, Employee.salon_id == salon_id)).join(
                Service, and_(Service.id == Appointment.service_id, Service.salon_id == salon_id)).join(
                Customer, and_(Customer.id == Appointment.customer_id, Customer.tenant_id == tenant_id)).where(
                    *scope, Appointment.status == 'confirmed', Appointment.starts_at >= now
                ).order_by(Appointment.starts_at, Appointment.id).limit(8)
            upcoming = [{"id": str(a.id), "starts_at": a.starts_at.isoformat(), "ends_at": a.ends_at.isoformat(),
                         "employee_name": en, "service_name": sn, "customer_name": cn,
                         "source": a.source} for a, en, sn, cn in session.execute(query)]
            return {"date": day.isoformat(), "timezone": salon.timezone, "generated_at": now.isoformat(),
                    "counts": counts, "active_employees": len(active), "capacity_minutes": int(total // 60),
                    "occupied_minutes": int(busy // 60), "remaining_free_minutes": int(remaining // 60) if allows_day(published,day) else 0,
                    "schedule_published": allows_day(published,day), "next_week_published": allows_day(published,next_week),
                    "occupancy_percent": round(100 * busy / total, 1) if total else None,
                    "booking_values": [{"currency": c, "amount": str(v)} for c,v in sorted(amounts.items())] if employee_id is None else None,
                    "remaining_appointments": remaining_appointments,
                    "unpriced_count": unpriced if employee_id is None else None, "upcoming": upcoming}
