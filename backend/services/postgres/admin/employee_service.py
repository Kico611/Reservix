"""Owner-scoped employee directory and lifecycle. No physical deletion."""
from collections import defaultdict
from datetime import datetime, timezone
import re
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from models import Appointment, Employee, EmployeeService, Membership, Service, User
from repositories.postgres import EmployeeRepository, AppointmentRepository, UserRepository
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.auth.account_service import _lock_actor, _issue_setup, _audit
from services.auth.account_policy import may_reset_account, SETUP_LIFETIME
from services.auth.identifiers import normalize_email
from core.webhook_security import db_safe_text


class EmployeeConflict(Exception):
    pass


def employee_fields(name, phone_number):
    name = name.strip()
    phone = (phone_number or '').strip() or None
    if not 1 <= len(name) <= 150 or not db_safe_text(name):
        raise ValueError('Invalid name')
    if phone is not None and (len(phone) > 30 or not re.fullmatch(r'[+0-9][0-9 ()+.-]*', phone) or not any(c.isdigit() for c in phone)):
        raise ValueError('Invalid phone')
    return name, phone


class EmployeeAdminService:
    def __init__(self, session_factory, clock=lambda: datetime.now(timezone.utc)):
        self.factory = session_factory
        self.clock = clock

    def list(self, token, tenant_id, salon_id):
        with self.factory() as session:
            actor = AuthorizationService(session, token).require_salon_management(tenant_id, salon_id)
            employees = EmployeeRepository(session).list_by_salon(tenant_id, salon_id, active_only=False)
            links = defaultdict(list)
            for member, user in session.execute(select(Membership, User).join(User, User.id == Membership.user_id).where(
                    Membership.tenant_id == tenant_id, Membership.salon_id == salon_id, Membership.role == 'employee')):
                links[member.employee_id].append((member, user))
            own = session.scalar(select(Membership.employee_id).where(Membership.user_id == actor.user_id,
                Membership.tenant_id == tenant_id, Membership.salon_id == salon_id, Membership.role == 'employee'))
            user_ids = {u.id for pairs in links.values() for _, u in pairs}
            all_memberships = defaultdict(list)
            if user_ids:
                for m in session.scalars(select(Membership).where(Membership.user_id.in_(user_ids))):
                    all_memberships[m.user_id].append(m)
            out = []
            for e in employees:
                pairs = links[e.id]
                account = None
                if len(pairs) == 1:
                    m, u = pairs[0]
                    account = {'id': str(u.id), 'email': u.email,
                               'state': 'inactive' if not (u.is_active and m.is_active and e.is_active) else ('ready' if u.password_hash else 'setup'),
                               'can_reset': bool(e.is_active and m.is_active and u.is_active and u.email and may_reset_account(actor,u.id,u.is_super_admin,all_memberships[u.id],tenant_id))}
                out.append({'id': str(e.id), 'name': e.name, 'phone_number': e.phone_number,
                            'active': e.is_active, 'version': e.updated_at.isoformat(), 'is_self': e.id == own,
                            'account': account, 'account_conflict': len(pairs)>1})
            return {'employees': out}

    def create(self, token, tenant_id, salon_id, name, phone_number, email=None):
        name, phone = employee_fields(name, phone_number)
        if email is not None:
            email = normalize_email(email)
        try:
            with self.factory.begin() as session:
                actor = _lock_actor(session, token).require_salon_management(tenant_id, salon_id)
                repo = UserRepository(session)
                if email is not None and repo.get_by_email(email) is not None:
                    raise EmployeeConflict('Email already in use')
                row = EmployeeRepository(session).create(tenant_id=tenant_id,salon_id=salon_id,name=name,phone_number=phone)
                result = {'id': str(row.id)}
                if email is not None:
                    user = repo.create(email=email, full_name=name)
                    repo.assign_membership(user_id=user.id,tenant_id=tenant_id,role='employee',salon_id=salon_id,employee_id=row.id)
                    result.update(_issue_setup(session, user, SETUP_LIFETIME))
                    _audit(session, actor.user_id, user.id, 'account_created')
            return result
        except IntegrityError:
            raise EmployeeConflict('Employee or account already exists') from None

    def update(self, token, tenant_id, salon_id, employee_id, data):
        name, phone = employee_fields(data['name'],data.get('phone_number'))
        if data['active'] not in ('yes','no'):
            raise ValueError('Invalid status')
        active = data['active'] == 'yes'
        with self.factory.begin() as session:
            _lock_actor(session,token).require_salon_management(tenant_id,salon_id)
            row = AppointmentRepository(session).lock_employee(tenant_id,salon_id,employee_id)
            if row is None or row.archived_at is not None or row.updated_at.isoformat()!=data['version']:
                raise EmployeeConflict('Employee changed')
            if row.is_active and not active:
                if session.scalar(select(Appointment.id).where(Appointment.tenant_id==tenant_id,
                        Appointment.salon_id==salon_id, Appointment.employee_id==employee_id,
                        Appointment.status=='confirmed',Appointment.ends_at>self.clock()).limit(1)) is not None:
                    raise EmployeeConflict('Employee has confirmed appointments')
            row.name, row.phone_number, row.is_active = name, phone, active
            session.flush()
            return {'id':str(row.id)}

    def archive(self, token, tenant_id, salon_id, employee_id, version):
        """Hide permanently from operational lists, without deleting history."""
        with self.factory.begin() as session:
            actor = _lock_actor(session, token).require_salon_management(tenant_id, salon_id)
            row = AppointmentRepository(session).lock_employee(tenant_id, salon_id, employee_id)
            if row is None or row.archived_at is not None or row.updated_at.isoformat() != version:
                raise EmployeeConflict('Employee changed')
            members = list(session.scalars(select(Membership).where(
                Membership.tenant_id == tenant_id, Membership.salon_id == salon_id,
                Membership.employee_id == employee_id, Membership.role == 'employee')
                .order_by(Membership.id).with_for_update(of=Membership)))
            if any(m.user_id == actor.user_id for m in members):
                raise EmployeeConflict('Cannot archive own linked employee')
            now = self.clock()
            if session.scalar(select(Appointment.id).where(
                    Appointment.tenant_id == tenant_id, Appointment.salon_id == salon_id,
                    Appointment.employee_id == employee_id, Appointment.status == 'confirmed',
                    Appointment.ends_at > now).limit(1)) is not None:
                raise EmployeeConflict('Employee has confirmed appointments')
            # Retain account and other salon memberships; revoke this salon membership.
            for member in members:
                member.is_active = False
                member.updated_at = func.clock_timestamp()
            assignments = list(session.scalars(select(EmployeeService).where(
                EmployeeService.salon_id == salon_id, EmployeeService.employee_id == employee_id,
                EmployeeService.is_active.is_(True))))
            service_ids = {a.service_id for a in assignments}
            # Existing catalog versions must become stale when assignments change.
            if service_ids:
                for service in session.scalars(select(Service).where(
                        Service.salon_id == salon_id, Service.id.in_(service_ids))
                        .order_by(Service.id).with_for_update(of=Service)):
                    service.updated_at = func.clock_timestamp()
            for assignment in assignments:
                assignment.is_active = False
            row.is_active = False
            row.archived_at = now
            row.updated_at = func.clock_timestamp()
            session.flush()
            return {'id': str(row.id)}
