"""Scoped calendar reads and owner-only appointment writes."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from collections import defaultdict
from sqlalchemy import select, and_
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from models import Appointment, Customer, Employee, Salon, Service, WorkingHours, ScheduleOverride, TimeBlock
from repositories.postgres import AppointmentRepository, CustomerRepository, ServiceRepository
from services.auth.authorization_service import AuthorizationService, AccessDenied
from services.auth.account_service import _lock_actor
from services.postgres.admin.dashboard_metrics import day_bounds, working_intervals
from services.postgres.booking.publication_policy import published_weeks, allows_day
from services.postgres.booking.booking_service import BookingService
from services.postgres.booking.exceptions import SlotUnavailableError, BookingOfferChangedError, AppointmentNotFoundError, CancellationNotAllowedError


def calendar_dates(day, today, view):
    day = day or today
    if not date(2000, 1, 1) <= day <= date(2100, 12, 24) or view not in ('day', 'week'):
        raise ValueError('Invalid calendar range')
    first = day - timedelta(days=day.weekday()) if view == 'week' else day
    return [first + timedelta(days=i) for i in range(7 if view == 'week' else 1)]


def serialize_slot(slot):
    return {'starts_at': slot.starts_at.isoformat(), 'ends_at': slot.ends_at.isoformat(),
            'price': str(slot.price) if slot.price is not None else None, 'currency': slot.currency,
            'duration_minutes': slot.duration_minutes}


def aware_time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('Timezone required')
    return result.astimezone(timezone.utc)


from services.postgres.admin.calendar_edit_service import CalendarEditMixin


class CalendarService(CalendarEditMixin):
    def __init__(self, session_factory, clock=lambda: datetime.now(timezone.utc)):
        self.factory = session_factory
        self.clock = clock

    @staticmethod
    def _scope(session, token, tenant_id, salon_id, employee_id=None, write=False):
        auth = AuthorizationService(session, token)
        if write or employee_id is None:
            principal = auth.require_salon_management(tenant_id, salon_id)
        else:
            principal = auth.require_employee_access(tenant_id, salon_id, employee_id)
        salon = session.scalar(select(Salon).where(Salon.id == salon_id, Salon.tenant_id == tenant_id, Salon.is_active.is_(True)))
        if salon is None:
            raise AccessDenied('Access denied')
        return salon, principal.can_manage_tenant(tenant_id)

    @staticmethod
    def _action_scope(session, token, tenant_id, salon_id, employee_id=None, *, write=False):
        """Resolve employee identity from authenticated membership, never a role claim.

        Owners may manage the salon, including historical inactive staff. Employees
        may only act for their own active membership. For mutations recheck after
        acquiring the employee lock, which also serializes archive/deactivation.
        """
        auth = _lock_actor(session, token) if write else AuthorizationService(session, token)
        principal = auth.require_authenticated()
        owner = principal.can_manage_tenant(tenant_id)
        own = None
        if owner:
            auth.require_salon_management(tenant_id, salon_id)
        else:
            ids = {m.employee_id for m in principal.memberships if m.role == 'employee'
                   and m.tenant_id == tenant_id and m.salon_id == salon_id and m.employee_id is not None}
            if len(ids) != 1:
                raise AccessDenied('Access denied')
            own = next(iter(ids))
            if employee_id is not None and employee_id != own:
                raise AccessDenied('Access denied')
            auth.require_employee_access(tenant_id, salon_id, own)
        salon = session.scalar(select(Salon).where(Salon.id == salon_id,
            Salon.tenant_id == tenant_id, Salon.is_active.is_(True)))
        if salon is None:
            raise AccessDenied('Access denied')
        return salon, owner, own

    @staticmethod
    def _check_target(own, employee_id):
        if own is not None and own != employee_id:
            raise AccessDenied('Access denied')

    def overview(self, token, tenant_id, salon_id, employee_id, day, view):
        with self.factory() as session:
            salon, manager = self._scope(session, token, tenant_id, salon_id, employee_id)
            zone = ZoneInfo(salon.timezone)
            now = self.clock().astimezone(timezone.utc)
            today = now.astimezone(zone).date()
            days = calendar_dates(day, today, view)
            published=published_weeks(session,tenant_id,salon_id,days[0],days[-1])
            start, end = day_bounds(days[0], zone)[0], day_bounds(days[-1], zone)[1]
            scope = [Appointment.tenant_id == tenant_id, Appointment.salon_id == salon_id]
            workers = select(Employee).where(Employee.salon_id == salon_id, Employee.archived_at.is_(None))
            if employee_id is not None:
                scope.append(Appointment.employee_id == employee_id)
                workers = workers.where(Employee.id == employee_id)
            staff = list(session.scalars(workers.order_by(Employee.name, Employee.id)))
            ids = [e.id for e in staff]
            weekly, overrides, blocks = defaultdict(list), {}, defaultdict(list)
            if ids:
                for row in session.scalars(select(WorkingHours).where(WorkingHours.employee_id.in_(ids))):
                    weekly[row.employee_id, row.day_of_week].append(row)
                for row in session.scalars(select(ScheduleOverride).where(ScheduleOverride.employee_id.in_(ids), ScheduleOverride.date.between(days[0], days[-1]))):
                    overrides[row.employee_id, row.date] = row
                for row in session.scalars(select(TimeBlock).where(TimeBlock.employee_id.in_(ids), TimeBlock.starts_at < end, TimeBlock.ends_at > start)):
                    blocks[row.employee_id].append(row)
            query = select(Appointment, Employee.name, Service.name, Customer.full_name,
                Customer.phone_number).select_from(Appointment).join(
                Employee, and_(Employee.id == Appointment.employee_id, Employee.salon_id == salon_id)).join(
                Service, and_(Service.id == Appointment.service_id, Service.salon_id == salon_id)).join(
                Customer, and_(Customer.id == Appointment.customer_id, Customer.tenant_id == tenant_id)).where(
                *scope, Appointment.starts_at < end, Appointment.ends_at > start).order_by(Appointment.starts_at, Appointment.id)
            rows = session.execute(query).all()
            bookings = []
            for a, en, sn, cn, phone in rows:
                bookings.append({'id': str(a.id), 'employee_id': str(a.employee_id), 'employee_name': en,
                    'service_name': sn, 'service_id': str(a.service_id), 'customer_name': cn,
                    'customer_phone': phone if a.source == 'whatsapp' else None,
                    'version': a.updated_at.isoformat(),
                    'starts_at': a.starts_at.isoformat(), 'ends_at': a.ends_at.isoformat(),
                    'status': a.status, 'source': a.source, 'notes': a.notes,
                    'price': str(a.price) if manager and a.price is not None else None, 'currency': a.currency if manager else None})
            result_days = []
            for d in days:
                lo, hi = day_bounds(d, zone)
                shifts = []
                for e in staff:
                    if not e.is_active:
                        continue
                    intervals = working_intervals(d, zone, weekly[e.id, d.weekday()], overrides.get((e.id, d)))
                    shifts.append({'employee_id': str(e.id), 'intervals': [[a.isoformat(), b.isoformat()] for a,b in intervals],
                        'blocks': [{'id': str(b.id), 'starts_at': max(b.starts_at, lo).isoformat(),
                                    'ends_at': min(b.ends_at, hi).isoformat(), 'type': b.block_type,
                                    'full_start': b.starts_at.isoformat(), 'full_end': b.ends_at.isoformat(),
                                    'reason': b.reason}
                                   for b in blocks[e.id] if b.starts_at < hi and b.ends_at > lo]})
                result_days.append({'date': d.isoformat(), 'published':allows_day(published,d), 'shifts': shifts,
                    'appointments': [a for a in bookings if aware_time(a['starts_at']) < hi and aware_time(a['ends_at']) > lo]})
            return {'today': today.isoformat(), 'selected_date': (day or today).isoformat(), 'timezone': salon.timezone,
                    'generated_at': now.isoformat(), 'days': result_days,
                    'employees': [{'id': str(e.id), 'name': e.name, 'active': e.is_active} for e in staff], 'can_manage': manager, 'can_edit': True}

    def catalog(self, token, tenant_id, salon_id):
        with self.factory() as session:
            _, _, own = self._action_scope(session, token, tenant_id, salon_id)
            repo = ServiceRepository(session)
            result = []
            for service in repo.list_by_salon(tenant_id, salon_id, bookable_only=True):
                options = [{'id': str(e.employee_id), 'name': e.employee_name}
                           for e in repo.list_employees_for_service(tenant_id, salon_id, service.id)
                           if own is None or e.employee_id == own]
                if options:
                    result.append({'id': str(service.id), 'name': service.name, 'employees': options})
            return result

    def slots(self, token, tenant_id, salon_id, employee_id, service_id, day):
        with self.factory() as session:
            self._action_scope(session, token, tenant_id, salon_id, employee_id)
            if not date(2000, 1, 1) <= day <= date(2100, 12, 24):
                raise ValueError('Invalid date')
            service = BookingService(session, self.clock)
            slots = service.availability_service.get_available_slots(tenant_id=tenant_id, salon_id=salon_id,
                employee_id=employee_id, service_id=service_id, start_date=day, now=self.clock(), packed=True)
            return [serialize_slot(s) for s in slots]

    def book(self, token, tenant_id, salon_id, employee_id, service_id, data):
        with self.factory.begin() as session:
            salon, _, own = self._action_scope(session, token, tenant_id, salon_id, employee_id, write=True)
            if own is not None:
                worker = AppointmentRepository(session).lock_employee(tenant_id, salon_id, employee_id)
                if worker is None or not worker.is_active:
                    raise AccessDenied('Access denied')
                self._action_scope(session, token, tenant_id, salon_id, employee_id)
            starts = aware_time(data['starts_at'])
            ends = aware_time(data['ends_at'])
            name = data['customer_name'].strip()
            phone = (data.get('phone_number') or '').strip() or None
            notes = (data.get('notes') or '').strip() or None
            if not name or len(name) > 150 or (notes and len(notes) > 500):
                raise ValueError('Invalid customer or notes')
            if phone:
                import re
                if not re.fullmatch(r'\+[1-9][0-9]{1,14}', phone):
                    raise ValueError('Invalid phone')
            try:
                price = Decimal(data['price']) if data['price'] is not None else None
            except InvalidOperation as exc:
                raise ValueError('Invalid price') from exc
            if price is not None and (not price.is_finite() or price < 0):
                raise ValueError('Invalid price')
            service = BookingService(session, self.clock)
            # Exact-slot preview is verified again under the existing employee lock by BookingService.
            day = starts.astimezone(ZoneInfo(salon.timezone)).date()
            slots = service.availability_service.get_available_slots(tenant_id=tenant_id, salon_id=salon_id,
                employee_id=employee_id, service_id=service_id, start_date=day, now=self.clock(), exact_start=starts)
            if not slots:
                raise SlotUnavailableError('Slot no longer available')
            slot = slots[0]
            if slot.ends_at != ends or slot.price != price or slot.currency != data['currency']:
                raise BookingOfferChangedError('Offer changed')
            customers = CustomerRepository(session)
            customer = customers.get_by_phone(tenant_id, phone) if phone else None
            if customer is None:
                try:
                    with session.begin_nested():
                        customer = customers.create(tenant_id=tenant_id, full_name=name, phone_number=phone)
                except IntegrityError as exc:
                    if getattr(getattr(exc.orig, 'diag', None), 'constraint_name', None) != 'uq_customers_tenant_phone':
                        raise
                    raise SlotUnavailableError('Customer changed, reload') from exc
            result = service.book(tenant_id=tenant_id, salon_id=salon_id, employee_id=employee_id,
                service_id=service_id, customer_id=customer.id, starts_at=starts, source='admin', notes=notes, expected_slot=slot)
            return {'id': str(result.id), 'status': result.status}

    def status(self, token, tenant_id, salon_id, appointment_id, status, version=None):
        with self.factory.begin() as session:
            _, _, own = self._action_scope(session, token, tenant_id, salon_id, write=True)
            if status not in ('cancelled', 'completed', 'no_show'):
                raise ValueError('Invalid status')
            repo = AppointmentRepository(session)
            a = repo.get_by_id(tenant_id, salon_id, appointment_id)
            if a is None:
                raise AppointmentNotFoundError('Not found')
            original_employee = a.employee_id
            self._check_target(own, original_employee)
            if own is not None and version is None:
                raise ValueError("Appointment version required")
            if repo.lock_employee(tenant_id, salon_id, original_employee) is None:
                raise AppointmentNotFoundError('Not found')
            self._action_scope(session, token, tenant_id, salon_id, original_employee)
            a = repo.get_by_id(tenant_id, salon_id, appointment_id, lock=True)
            if a is None:
                raise AppointmentNotFoundError('Not found')
            if a.employee_id != original_employee or (version is not None and a.updated_at != aware_time(version)):
                raise BookingOfferChangedError('Appointment changed')
            if status == 'cancelled':
                result = BookingService(session, self.clock).cancel(tenant_id=tenant_id, salon_id=salon_id, appointment_id=appointment_id)
                return {'id': str(result.id), 'status': result.status}
            if a.ends_at > self.clock() or a.status not in ('confirmed', 'completed', 'no_show'):
                raise CancellationNotAllowedError('Status cannot change')
            if a.status == status:
                return {'id': str(a.id), 'status': a.status}
            a.status = status
            a.updated_at = func.clock_timestamp()
            session.flush()
            return {'id': str(a.id), 'status': a.status}
