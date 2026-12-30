"""Owner calendar mutations. Employee locks precede appointment locks.
Existing reminder ledger is intentionally retained (one reminder per appointment).
"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from models import Appointment, AppointmentReminder, TimeBlock
from repositories.postgres import AppointmentRepository, ScheduleRepository
from services.postgres.booking.booking_service import BookingService
from services.postgres.booking.availability_service import local_datetime_to_utc
from services.postgres.booking.exceptions import (
    AppointmentNotFoundError, CancellationNotAllowedError, SlotUnavailableError,
    BookingOfferChangedError,
)


class ExcludingAppointmentRepository(AppointmentRepository):
    """Only for an authorized edit; never use for ordinary booking."""
    def __init__(self, session, excluded_id):
        super().__init__(session)
        self.excluded_id = excluded_id

    def list_busy_intervals(self, tenant_id, salon_id, employee_id, starts_at, ends_at):
        starts_at, ends_at = self._validate_interval(starts_at, ends_at)
        return list(self.session.execute(select(Appointment.starts_at, Appointment.ends_at).where(
            Appointment.tenant_id == tenant_id, Appointment.salon_id == salon_id,
            Appointment.employee_id == employee_id, Appointment.id != self.excluded_id,
            Appointment.status == 'confirmed', Appointment.starts_at < ends_at,
            Appointment.ends_at > starts_at).order_by(Appointment.starts_at)).tuples())


def edit_time(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('Timezone required')
    return result.astimezone(timezone.utc)


def is_full_day_block(data):
    return (data.get('block_type') in ('vacation', 'sick_leave')
            and data.get('start_time') in ('00:00', '00:00:00')
            and data.get('end_time') in ('00:00', '00:00:00'))


def block_times(data, zone):
    values = []
    for prefix in ('start', 'end'):
        day = date.fromisoformat(data[prefix + '_date'])
        hour = time.fromisoformat(data[prefix + '_time'])
        if not date(2000, 1, 1) <= day <= date(2100, 12, 24) or hour.tzinfo is not None or hour.second or hour.microsecond:
            raise ValueError('Invalid local datetime')
        value = local_datetime_to_utc(day, hour, zone)
        if value is None:
            raise ValueError('Ambiguous or nonexistent local time')
        values.append(value)
    a, b = values
    if is_full_day_block(data):
        days = (date.fromisoformat(data['end_date']) - date.fromisoformat(data['start_date'])).days
        valid = 1 <= days <= 31 and b > a
    else:
        valid = timedelta(0) < b - a <= timedelta(days=31)
    if not valid:
        raise ValueError('Invalid block interval')
    return a, b


def block_window(data, zone, now):
    start, end = block_times(data, zone)
    if start < now:
        if not is_full_day_block(data) or start.astimezone(zone).date() != now.astimezone(zone).date():
            raise ValueError('Block cannot start in the past')
        start = now
    if end <= start:
        raise ValueError('Invalid block interval')
    return start, end


def clean_note(value):
    if value is None:
        return None
    value = value.strip()
    if len(value) > 500 or '\x00' in value:
        raise ValueError('Invalid note')
    return value or None


class CalendarEditMixin:
    @staticmethod
    def _get_appointment(repo, tenant_id, salon_id, appointment_id, lock=False):
        row = repo.get_by_id(tenant_id, salon_id, appointment_id, lock=lock)
        if row is None:
            raise AppointmentNotFoundError('Not found')
        return row

    def _lock_edit(self, session, tenant_id, salon_id, appointment_id, version, target_employee=None, *, token, own):
        repo = AppointmentRepository(session)
        row = self._get_appointment(repo, tenant_id, salon_id, appointment_id)
        old_employee = row.employee_id
        self._check_target(own, old_employee)
        if target_employee is not None:
            self._check_target(own, target_employee)
        for employee_id in sorted({old_employee, target_employee or old_employee}):
            employee = repo.lock_employee(tenant_id, salon_id, employee_id)
            if employee is None or (employee_id == target_employee and not employee.is_active):
                raise SlotUnavailableError('Employee unavailable')
        self._action_scope(session, token, tenant_id, salon_id, old_employee)
        row = self._get_appointment(repo, tenant_id, salon_id, appointment_id, lock=True)
        if row.employee_id != old_employee or row.updated_at != edit_time(version):
            raise BookingOfferChangedError('Appointment changed')
        return row

    def _edit_slots(self, session, appointment, employee_id, service_id, day, exact=None):
        service = BookingService(session, self.clock)
        service.availability_service.appointment_repository = ExcludingAppointmentRepository(session, appointment.id)
        return service.availability_service.get_available_slots(
            tenant_id=appointment.tenant_id, salon_id=appointment.salon_id, employee_id=employee_id,
            service_id=service_id, start_date=day, now=self.clock(), packed=exact is None, exact_start=exact, lock_publication=exact is not None)

    def move_slots(self, token, tenant_id, salon_id, appointment_id, employee_id, service_id, day):
        from services.postgres.admin.calendar_service import serialize_slot
        with self.factory() as session:
            _, _, own = self._action_scope(session, token, tenant_id, salon_id, employee_id)
            if not date(2000, 1, 1) <= day <= date(2100, 12, 24):
                raise ValueError('Invalid date')
            row = self._get_appointment(AppointmentRepository(session), tenant_id, salon_id, appointment_id)
            self._check_target(own, row.employee_id)
            if row.status != 'confirmed' or row.starts_at <= self.clock():
                raise CancellationNotAllowedError('Appointment cannot be moved')
            return [serialize_slot(s) for s in self._edit_slots(session, row, employee_id, service_id, day)]

    def move(self, token, tenant_id, salon_id, appointment_id, employee_id, service_id, data):
        with self.factory.begin() as session:
            salon, _, own = self._action_scope(session, token, tenant_id, salon_id, employee_id, write=True)
            row = self._lock_edit(session, tenant_id, salon_id, appointment_id, data['version'], employee_id, token=token, own=own)
            now = self.clock()
            if row.status != 'confirmed' or row.starts_at <= now:
                raise CancellationNotAllowedError('Appointment cannot be moved')
            starts, ends = edit_time(data['starts_at']), edit_time(data['ends_at'])
            day = starts.astimezone(ZoneInfo(salon.timezone)).date()
            if not date(2000, 1, 1) <= day <= date(2100, 12, 24) or starts <= now:
                raise ValueError('Invalid appointment date')
            try:
                price = Decimal(data['price']) if data['price'] not in ('', None) else None
            except InvalidOperation as exc:
                raise ValueError('Invalid price') from exc
            if price is not None and (not price.is_finite() or price < 0):
                raise ValueError('Invalid price')
            slots = self._edit_slots(session, row, employee_id, service_id, day, exact=starts)
            if not slots:
                raise SlotUnavailableError('Requested appointment unavailable')
            slot = slots[0]
            if slot.ends_at != ends or slot.price != price or slot.currency != data['currency']:
                raise BookingOfferChangedError('Offer changed')
            # Preserve historical booking identity, customer, channel, source and notes.
            # Ledger and outbox remain intact. Dispatch revalidates due date and message text.
            try:
                with session.begin_nested():
                    row.employee_id, row.service_id = employee_id, service_id
                    row.starts_at, row.ends_at = slot.starts_at, slot.ends_at
                    row.price, row.currency = slot.price, slot.currency
                    row.updated_at = func.clock_timestamp()
                    session.flush()
            except IntegrityError as exc:
                if BookingService._is_overlap_error(exc):
                    raise SlotUnavailableError('Requested appointment unavailable') from exc
                raise
            return {'id': str(row.id), 'status': row.status,
                    'reminder_recorded': session.get(AppointmentReminder, row.id) is not None}

    def edit_notes(self, token, tenant_id, salon_id, appointment_id, version, notes):
        with self.factory.begin() as session:
            _, _, own = self._action_scope(session, token, tenant_id, salon_id, write=True)
            row = self._lock_edit(session, tenant_id, salon_id, appointment_id, version, token=token, own=own)
            row.notes = clean_note(notes)
            row.updated_at = func.clock_timestamp()
            session.flush()
            return {'id': str(row.id), 'status': row.status}

    def add_block(self, token, tenant_id, salon_id, employee_id, data):
        with self.factory.begin() as session:
            salon, _, own = self._action_scope(session, token, tenant_id, salon_id, employee_id, write=True)
            repo = AppointmentRepository(session)
            employee = repo.lock_employee(tenant_id, salon_id, employee_id)
            if employee is None or not employee.is_active:
                raise SlotUnavailableError('Employee unavailable')
            self._action_scope(session, token, tenant_id, salon_id, employee_id)
            start, end = block_window(data, ZoneInfo(salon.timezone), self.clock())
            if repo.list_busy_intervals(tenant_id, salon_id, employee_id, start, end):
                raise SlotUnavailableError('Block overlaps confirmed appointments')
            schedule = ScheduleRepository(session)
            if schedule.list_time_blocks(tenant_id, salon_id, employee_id, start, end):
                raise SlotUnavailableError('Block overlaps existing block')
            block = schedule.create_time_block(tenant_id=tenant_id, salon_id=salon_id,
                employee_id=employee_id, starts_at=start, ends_at=end,
                block_type=data['block_type'], reason=clean_note(data.get('reason')))
            return {'id': str(block.id)}

    def remove_block(self, token, tenant_id, salon_id, employee_id, block_id):
        with self.factory.begin() as session:
            self._action_scope(session, token, tenant_id, salon_id, employee_id, write=True)
            if AppointmentRepository(session).lock_employee(tenant_id, salon_id, employee_id) is None:
                raise AppointmentNotFoundError('Not found')
            self._action_scope(session, token, tenant_id, salon_id, employee_id)
            row = session.scalar(select(TimeBlock).where(TimeBlock.id == block_id,
                TimeBlock.employee_id == employee_id).with_for_update().execution_options(populate_existing=True))
            if row is None:
                raise AppointmentNotFoundError('Not found')
            if row.ends_at <= self.clock():
                raise CancellationNotAllowedError('Past block cannot be removed')
            if not ScheduleRepository(session).delete_time_block(tenant_id, salon_id, employee_id, block_id):
                raise AppointmentNotFoundError('Not found')
            return {'id': str(block_id)}
