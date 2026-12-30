"""Salon-scoped catalog administration. Preserve historical booking snapshots."""
import re
from decimal import Decimal
from datetime import datetime, timezone
from uuid import UUID
from sqlalchemy import select, func
from models import Appointment, Employee, EmployeeService, Salon, Service
from repositories.postgres import ServiceRepository
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.auth.account_service import _lock_actor
from core.webhook_security import db_safe_text


class ServiceConflict(Exception):
    pass


def duration(value, optional=False):
    if value is None and optional:
        return None
    if type(value) is not int or not 1 <= value <= 1440:
        raise ValueError('Invalid duration')
    return value


def price(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,8}(\.[0-9]{1,2})?', value):
        raise ValueError('Invalid price')
    return Decimal(value)


def service_fields(data, *, update=False):
    expected = {'name', 'description', 'duration_minutes', 'price', 'active', 'assignments'} | ({'version'} if update else set())
    if not isinstance(data, dict) or set(data) not in (expected, expected | {"currency"}):
        raise ValueError('Invalid service fields')
    if "currency" in data and data["currency"] not in ("BAM", "EUR"):
        raise ValueError("Invalid currency")
    name, description = data['name'], data['description']
    if not db_safe_text(name) or not 1 <= len(name.strip()) <= 150:
        raise ValueError('Invalid name')
    if description is not None and (not db_safe_text(description) or len(description) > 1000):
        raise ValueError('Invalid description')
    if type(data['active']) is not bool or (update and (not isinstance(data['version'], str) or len(data['version']) > 64)):
        raise ValueError('Invalid status or version')
    assignments = data['assignments']
    if not isinstance(assignments, list) or len(assignments) > 500:
        raise ValueError('Invalid assignments')
    options = {}
    for row in assignments:
        if not isinstance(row, dict) or set(row) != {'employee_id','custom_duration_minutes','custom_price'}:
            raise ValueError('Invalid assignment')
        if not isinstance(row['employee_id'], str) or len(row['employee_id']) != 36:
            raise ValueError('Invalid employee id')
        eid = UUID(row['employee_id'])
        if eid in options:
            raise ValueError('Duplicate employee')
        options[eid] = (duration(row['custom_duration_minutes'], True), price(row['custom_price']))
    return name.strip(), (description or '').strip() or None, duration(data['duration_minutes']), price(data['price']), data['active'], options


def amount(value):
    return None if value is None else str(value)


class ServiceAdminService:
    def __init__(self, session_factory):
        self.factory = session_factory

    def list(self, token, tenant_id, salon_id):
        with self.factory() as session:
            AuthorizationService(session, token).require_salon_management(tenant_id, salon_id)
            salon = session.scalar(select(Salon).where(Salon.id==salon_id, Salon.tenant_id==tenant_id))
            workers = list(session.scalars(select(Employee).where(Employee.salon_id==salon_id, Employee.archived_at.is_(None)).order_by(Employee.name,Employee.id)))
            # One statement for service + assignment state, including version.
            rows = session.execute(select(Service, EmployeeService).outerjoin(EmployeeService,
                (EmployeeService.service_id==Service.id) & (EmployeeService.salon_id==Service.salon_id) & EmployeeService.is_active.is_(True))
                .where(Service.salon_id==salon_id, Service.archived_at.is_(None)).order_by(Service.name,Service.id,EmployeeService.employee_id))
            result = {}
            for service, assignment in rows:
                item = result.setdefault(service.id, {'id':str(service.id),'name':service.name,'description':service.description,
                    'duration_minutes':service.duration_minutes,'price':amount(service.price),'active':service.is_active,
                    'version':service.updated_at.isoformat(),'assignments':[]})
                if assignment is not None:
                    item['assignments'].append({'employee_id':str(assignment.employee_id),
                        'custom_duration_minutes':assignment.custom_duration_minutes,'custom_price':amount(assignment.custom_price)})
            return {'currency':salon.currency,'employees':[{'id':str(w.id),'name':w.name,'active':w.is_active} for w in workers], 'services':list(result.values())}

    def save(self, token, tenant_id, salon_id, service_id, data):
        name, desc, minutes, cost, active, options = service_fields(data, update=service_id is not None)
        with self.factory.begin() as session:
            _lock_actor(session,token).require_salon_management(tenant_id,salon_id)
            # Serialize catalog writers for this salon, compatible with FK key-share
            # locks from bookings. All staff locks follow UUID order, as in moves.
            salon = session.scalar(select(Salon).where(Salon.id==salon_id,Salon.tenant_id==tenant_id,
                Salon.is_active.is_(True)).with_for_update(key_share=True).execution_options(populate_existing=True))
            if salon is None:
                raise AccessDenied('Access denied')
            if 'currency' in data and data['currency'] != salon.currency:
                raise ServiceConflict('Salon currency changed')
            workers = list(session.scalars(select(Employee).where(Employee.salon_id==salon_id, Employee.archived_at.is_(None))
                .order_by(Employee.id).with_for_update(of=Employee).execution_options(populate_existing=True)))
            by_id = {w.id:w for w in workers}
            if not set(options) <= set(by_id):
                raise ValueError('Unknown employee')
            repo = ServiceRepository(session)
            existing = repo.list_by_salon(tenant_id,salon_id,active_only=False)
            row = next((s for s in existing if s.id==service_id),None)
            if service_id is not None and (row is None or row.updated_at.isoformat()!=data['version']):
                raise ServiceConflict('Service changed')
            if any(s.id!=service_id and s.name.casefold()==name.casefold() for s in existing):
                raise ServiceConflict('Name already exists')
            old = {} if row is None else {a.employee_id:a for a in session.scalars(select(EmployeeService).where(
                EmployeeService.salon_id==salon_id,EmployeeService.service_id==service_id))}
            for eid, (custom_duration, custom_price) in options.items():
                if not by_id[eid].is_active:
                    previous = old.get(eid)
                    if previous is None or not previous.is_active or (previous.custom_duration_minutes,previous.custom_price)!=(custom_duration,custom_price):
                        raise ServiceConflict('Inactive employee')
            if row is None:
                row=repo.create(tenant_id=tenant_id,salon_id=salon_id,name=name,duration_minutes=minutes,price=cost,description=desc)
            row.name,row.description,row.duration_minutes,row.price,row.is_active=name,desc,minutes,cost,active
            # Bump version even on assignment-only changes.
            row.updated_at=session.scalar(select(func.clock_timestamp()))
            for eid, (custom_duration,custom_price) in options.items():
                repo.assign_to_employee(tenant_id=tenant_id,salon_id=salon_id,employee_id=eid,service_id=row.id,
                    custom_duration_minutes=custom_duration,custom_price=custom_price)
            for eid, assignment in old.items():
                if eid not in options and assignment.is_active:
                    assignment.is_active=False
            session.flush()
            return {'id':str(row.id)}

    def archive(self, token, tenant_id, salon_id, service_id, data):
        if not isinstance(data, dict) or set(data) != {'version'} or not isinstance(data['version'], str) or len(data['version']) > 64:
            raise ValueError('Invalid version')
        with self.factory.begin() as session:
            _lock_actor(session, token).require_salon_management(tenant_id, salon_id)
            salon = session.scalar(select(Salon).where(Salon.id == salon_id, Salon.tenant_id == tenant_id,
                Salon.is_active.is_(True)).with_for_update(of=Salon, key_share=True).execution_options(populate_existing=True))
            if salon is None:
                raise AccessDenied('Access denied')
            # Synchronize with bookings, moves, employee archive and catalog updates.
            list(session.scalars(select(Employee).where(Employee.salon_id == salon_id)
                .order_by(Employee.id).with_for_update(of=Employee)))
            row = session.scalar(select(Service).where(Service.id == service_id, Service.salon_id == salon_id)
                .with_for_update(of=Service).execution_options(populate_existing=True))
            if row is None or row.archived_at is not None or row.updated_at.isoformat() != data['version']:
                raise ServiceConflict('Service changed')
            if session.scalar(select(EmployeeService.employee_id).where(
                    EmployeeService.salon_id == salon_id, EmployeeService.service_id == service_id,
                    EmployeeService.is_active.is_(True)).limit(1)) is not None:
                raise ServiceConflict('Service still assigned')
            now = session.scalar(select(func.clock_timestamp()))
            if session.scalar(select(Appointment.id).where(Appointment.tenant_id == tenant_id,
                    Appointment.salon_id == salon_id, Appointment.service_id == service_id,
                    Appointment.status == 'confirmed', Appointment.ends_at > now).limit(1)) is not None:
                raise ServiceConflict('Service has confirmed appointments')
            row.is_active = False
            row.archived_at = now
            row.updated_at = now
            session.flush()
            return {'id': str(row.id)}
