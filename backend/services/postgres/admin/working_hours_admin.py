"""Transactional schedule editing, coordinated with booking and block writers."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from zoneinfo import ZoneInfo
from sqlalchemy import select, delete
from models import Appointment, Employee, Salon, ScheduleOverride, WorkingHours, SchedulePublication
from repositories.postgres import AppointmentRepository, ScheduleRepository
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.auth.account_service import _lock_actor
from services.postgres.booking.working_hours_policy import (encode_intervals, local_override_intervals, monday, parse_week)
from services.postgres.booking.availability_service import local_datetime_to_utc, merge_intervals
from services.postgres.booking.publication_policy import published_weeks, allows_day


class ScheduleConflict(Exception):
    def __init__(self, message, conflicts=None):
        super().__init__(message)
        self.conflicts = conflicts or []


def snapshot(session, employee_id, week):
    standard = [[] for _ in range(7)]
    for row in session.scalars(select(WorkingHours).where(WorkingHours.employee_id==employee_id)):
        standard[row.day_of_week].append((row.start_time,row.end_time))
    standard = [encode_intervals(i) for i in standard]
    rows = {r.date:r for r in session.scalars(select(ScheduleOverride).where(
        ScheduleOverride.employee_id==employee_id, ScheduleOverride.date.between(week,week+timedelta(days=6))))}
    exceptions = [encode_intervals(local_override_intervals(rows[d])) if d in rows else None
                  for d in (week+timedelta(days=i) for i in range(7))]
    version = sha256(json.dumps([employee_id.hex, week.isoformat(), standard,exceptions],separators=(',',':')).encode()).hexdigest()
    return standard,exceptions,version


def utc_intervals(day, zone, local):
    result = []
    for a,b in local:
        start,end = local_datetime_to_utc(day,a,zone),local_datetime_to_utc(day,b,zone)
        if start is None or end is None or start >= end:
            continue
        result.append((start,end))
    return merge_intervals(result)


class WorkingHoursAdminService:
    def __init__(self, session_factory, clock=lambda: datetime.now(timezone.utc)):
        self.factory = session_factory
        self.clock = clock

    def overview(self, token, tenant_id, salon_id, employee_id=None, day=None):
        with self.factory() as session:
            auth=AuthorizationService(session,token)
            principal=auth.require_authenticated()
            manager=principal.can_manage_tenant(tenant_id)
            if manager:
                auth.require_salon_management(tenant_id,salon_id)
            else:
                if employee_id is None:
                    raise AccessDenied('Access denied')
                auth.require_employee_access(tenant_id,salon_id,employee_id)
            salon=session.scalar(select(Salon).where(Salon.id==salon_id,Salon.tenant_id==tenant_id,Salon.is_active.is_(True)))
            if salon is None:
                raise AccessDenied('Access denied')
            zone=ZoneInfo(salon.timezone)
            today=self.clock().astimezone(zone).date()
            week=monday(day or today)
            q=select(Employee).where(Employee.salon_id==salon_id,Employee.is_active.is_(True))
            if not manager:
                q=q.where(Employee.id==employee_id)
            employees=list(session.scalars(q.order_by(Employee.name,Employee.id)))
            ids={e.id for e in employees}
            if employee_id is not None and employee_id not in ids:
                raise AccessDenied('Access denied')
            employee_id=employee_id or (employees[0].id if employees else None)
            result={'employees':[{'id':str(e.id),'name':e.name} for e in employees], 'employee_id':str(employee_id) if employee_id else None,
                    'week':week.isoformat(),'today':today.isoformat(),'timezone':salon.timezone,'can_manage':manager,'can_edit':True,
                    'standard':None,'exceptions':None,'version':None}
            published=published_weeks(session,tenant_id,salon_id,week,week)
            result.update(manual_publication=published is not None, published=allows_day(published,week))
            if employee_id:
                result['standard'],result['exceptions'],result['version']=snapshot(session,employee_id,week)
            return result

    def publication(self, token, tenant_id, salon_id, data):
        if not isinstance(data,dict) or data.get('action') not in ('mode','publish'):
            raise ValueError('Invalid publication action')
        action=data['action']
        if action=='mode':
            if set(data)!={'action','manual','expected_manual'} or type(data['manual']) is not bool or type(data['expected_manual']) is not bool:
                raise ValueError('Invalid publication mode')
        elif set(data)!={'action','week'} or not isinstance(data['week'],str) or len(data['week'])!=10:
            raise ValueError('Invalid week')
        with self.factory.begin() as session:
            _lock_actor(session,token).require_salon_management(tenant_id,salon_id)
            salon=session.scalar(select(Salon).where(Salon.id==salon_id,Salon.tenant_id==tenant_id,Salon.is_active.is_(True))
                .with_for_update(of=Salon,key_share=True).execution_options(populate_existing=True))
            if salon is None:
                raise AccessDenied('Access denied')
            if action=='mode':
                if salon.manual_schedule_publication!=data['expected_manual']:
                    raise ScheduleConflict('Publication mode changed')
                if salon.manual_schedule_publication!=data['manual']:
                    # A fresh manual cycle requires explicit publication again.
                    session.execute(delete(SchedulePublication).where(SchedulePublication.salon_id==salon_id))
                    salon.manual_schedule_publication=data['manual']
                return {'manual_publication':data['manual']}
            week=date.fromisoformat(data['week'])
            today=self.clock().astimezone(ZoneInfo(salon.timezone)).date()
            if week!=monday(week) or week<monday(today):
                raise ValueError('Invalid publication week')
            if not salon.manual_schedule_publication:
                raise ScheduleConflict('Automatic publication enabled')
            if session.get(SchedulePublication,(salon_id,week)) is None:
                session.add(SchedulePublication(salon_id=salon_id,week_start=week))
            return {'published':True}

    def save(self, token, tenant_id, salon_id, employee_id, data):
        if not isinstance(data,dict) or set(data)!={'mode','week','version','schedule'} or data['mode'] not in ('standard','week'):
            raise ValueError('Invalid schedule')
        if not isinstance(data['week'],str) or len(data['week'])!=10 or not isinstance(data['version'],str) or len(data['version'])!=64:
            raise ValueError('Invalid version or date')
        week=date.fromisoformat(data['week'])
        if week!=monday(week):
            raise ValueError('Monday required')
        is_standard=data['mode']=='standard'
        schedule=parse_week(data['schedule'],allow_inherit=not is_standard)
        with self.factory.begin() as session:
            _lock_actor(session,token).require_employee_access(tenant_id,salon_id,employee_id)
            worker=AppointmentRepository(session).lock_employee(tenant_id,salon_id,employee_id)
            if worker is None or not worker.is_active:
                raise AccessDenied('Access denied')
            AuthorizationService(session,token).require_employee_access(tenant_id,salon_id,employee_id)
            salon=session.scalar(select(Salon).where(Salon.id==salon_id,Salon.tenant_id==tenant_id,Salon.is_active.is_(True)))
            if salon is None:
                raise AccessDenied('Access denied')
            zone=ZoneInfo(salon.timezone)
            now=self.clock().astimezone(timezone.utc)
            today=now.astimezone(zone).date()
            old_standard,old_exceptions,version=snapshot(session,employee_id,week)
            if version!=data['version']:
                raise ScheduleConflict('Schedule changed')
            encoded=[None if i is None else encode_intervals(i) for i in schedule]
            old=old_standard if is_standard else old_exceptions
            changed={i for i in range(7) if old[i]!=encoded[i]}
            if not is_standard and any(week+timedelta(days=i)<today for i in changed):
                raise ValueError('Past dates cannot be changed')
            if not is_standard:
                for i in changed:
                    if schedule[i] is None:
                        continue
                    target=week+timedelta(days=i)
                    for a,b in schedule[i]:
                        start,end=local_datetime_to_utc(target,a,zone),local_datetime_to_utc(target,b,zone)
                        if start is None or end is None or start>=end:
                            raise ValueError('Invalid local time for selected date')
            if not changed:
                return {'saved':True}
            standard=parse_week(old_standard,allow_inherit=False)
            q=select(Appointment).where(Appointment.tenant_id==tenant_id,Appointment.salon_id==salon_id,
                Appointment.employee_id==employee_id,Appointment.status=='confirmed',Appointment.ends_at>now)
            # For a dated week, no unrelated appointments are considered. Standard
            # edits check all future confirmed appointments, not merely the next 31 days.
            if not is_standard:
                lo=datetime.combine(week,datetime.min.time(),tzinfo=zone).astimezone(timezone.utc)
                hi=datetime.combine(week+timedelta(days=7),datetime.min.time(),tzinfo=zone).astimezone(timezone.utc)
                q=q.where(Appointment.starts_at<hi,Appointment.ends_at>lo)
            appointments=list(session.scalars(q.order_by(Appointment.starts_at,Appointment.id)))
            dates=set()
            for a in appointments:
                start=a.starts_at.astimezone(zone).date()
                end=(a.ends_at-timedelta(microseconds=1)).astimezone(zone).date()
                # Booking service does not create multi-day appointments; guard old imports.
                if (end-start).days>31:
                    raise ScheduleConflict('Long appointment requires manual review')
                dates.update(start+timedelta(days=i) for i in range((end-start).days+1))
            overrides={}
            if dates:
                overrides={r.date:local_override_intervals(r) for r in session.scalars(select(ScheduleOverride).where(
                    ScheduleOverride.employee_id==employee_id,ScheduleOverride.date.in_(dates)))}
            def proposed(day):
                if is_standard:
                    return overrides[day] if day in overrides else schedule[day.weekday()]
                idx=(day-week).days
                if 0<=idx<7 and idx in changed:
                    return standard[day.weekday()] if schedule[idx] is None else schedule[idx]
                return overrides.get(day,standard[day.weekday()])
            conflicts=[]
            for a in appointments:
                first=a.starts_at.astimezone(zone).date()
                last=(a.ends_at-timedelta(microseconds=1)).astimezone(zone).date()
                days=[first+timedelta(days=i) for i in range((last-first).days+1)]
                affected=any((d.weekday() in changed and d not in overrides) if is_standard else ((d-week).days in changed) for d in days)
                if not affected:
                    continue
                intervals=merge_intervals([interval for d in days for interval in utc_intervals(d,zone,proposed(d))])
                if not any(start<=a.starts_at and end>=a.ends_at for start,end in intervals):
                    conflicts.append({'id':str(a.id),'starts_at':a.starts_at.isoformat(),'ends_at':a.ends_at.isoformat()})
                    if len(conflicts)>=20:
                        break
            if conflicts:
                raise ScheduleConflict('Confirmed appointments outside new working hours',conflicts)
            repo=ScheduleRepository(session)
            scope=dict(tenant_id=tenant_id,salon_id=salon_id,employee_id=employee_id)
            for i in sorted(changed):
                intervals=schedule[i]
                if is_standard:
                    repo.replace_working_hours(**scope,day_of_week=i,intervals=intervals)
                else:
                    target=week+timedelta(days=i)
                    if intervals is None:
                        repo.delete_override(**scope,target_date=target)
                    else:
                        # Reuse the established single-interval contract for backwards compatibility.
                        row=repo.set_override(**scope,target_date=target,
                            start_time=intervals[0][0] if intervals else None,
                            end_time=intervals[0][1] if intervals else None,is_day_off=not intervals)
                        row.extra_intervals=encode_intervals(intervals[1:]) if len(intervals)>1 else None
                        session.flush()
            return {'saved':True}
