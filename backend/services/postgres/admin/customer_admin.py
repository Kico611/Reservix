"""Owner directory of clients with reservations at the selected salon.
Customer records are tenant-wide; phone/WhatsApp identities are read-only here.
"""
from datetime import datetime, timezone
from sqlalchemy import select, func, and_, or_
from models import Appointment, Customer, Employee, Service, Salon
from services.auth.authorization_service import AuthorizationService
from services.auth.account_service import _lock_actor
from services.postgres.admin.customer_policy import PAGE_SIZE, page_offset, search_text, customer_name


class CustomerNotFound(Exception):
    pass


class CustomerConflict(Exception):
    pass


def iso(value):
    return value.isoformat() if value is not None else None


class CustomerAdminService:
    def __init__(self, session_factory, clock=lambda: datetime.now(timezone.utc)):
        self.factory = session_factory
        self.clock = clock

    @staticmethod
    def _scope(session, token, tenant_id, salon_id):
        AuthorizationService(session, token).require_salon_management(tenant_id, salon_id)
        return session.scalar(select(Salon).where(Salon.id == salon_id, Salon.tenant_id == tenant_id))

    @staticmethod
    def _has_booking(tenant_id, salon_id):
        return select(Appointment.id).where(Appointment.tenant_id == tenant_id,
            Appointment.salon_id == salon_id, Appointment.customer_id == Customer.id).exists()

    @staticmethod
    def _stats(tenant_id, salon_id, now, customer_id=None):
        a = Appointment
        query = select(a.customer_id.label('customer_id'), func.count().label('total'),
            func.count().filter(a.status == 'completed').label('completed'),
            func.count().filter(a.status == 'cancelled').label('cancelled'),
            func.count().filter(a.status == 'no_show').label('no_show'),
            func.count().filter(a.status == 'confirmed', a.starts_at >= now).label('upcoming'),
            func.max(a.starts_at).filter(a.status == 'completed').label('last_visit'),
            func.min(a.starts_at).filter(a.status == 'confirmed', a.starts_at >= now).label('next_visit')
        ).where(a.tenant_id == tenant_id, a.salon_id == salon_id)
        if customer_id is not None:
            query = query.where(a.customer_id == customer_id)
        return query.group_by(a.customer_id).subquery()

    @staticmethod
    def _serialize(row, stats):
        return {'id': str(row.id), 'name': row.full_name, 'phone_number': row.phone_number,
            'version': iso(row.updated_at), 'total': stats.total, 'completed': stats.completed,
            'cancelled': stats.cancelled, 'no_show': stats.no_show, 'upcoming': stats.upcoming,
            'last_visit': iso(stats.last_visit), 'next_visit': iso(stats.next_visit)}

    def list(self, token, tenant_id, salon_id, q='', page=1):
        q, offset = search_text(q), page_offset(page)
        with self.factory() as session:
            salon = self._scope(session, token, tenant_id, salon_id)
            stats = self._stats(tenant_id, salon_id, self.clock())
            query = select(Customer, *stats.c).select_from(Customer).join(stats, stats.c.customer_id == Customer.id).where(Customer.tenant_id == tenant_id)
            if q:
                query = query.where(or_(Customer.full_name.icontains(q, autoescape=True), Customer.phone_number.contains(q, autoescape=True)))
            rows = session.execute(query.order_by(func.lower(Customer.full_name).asc().nulls_last(), Customer.id)
                .offset(offset).limit(PAGE_SIZE + 1)).all()
            return {'customers': [self._serialize(r[0], r) for r in rows[:PAGE_SIZE]],
                'timezone': salon.timezone, 'page': page, 'has_more': len(rows) > PAGE_SIZE}

    def detail(self, token, tenant_id, salon_id, customer_id, page=1):
        offset = page_offset(page)
        with self.factory() as session:
            salon = self._scope(session, token, tenant_id, salon_id)
            stats = self._stats(tenant_id, salon_id, self.clock(), customer_id)
            row = session.execute(select(Customer, *stats.c).select_from(Customer).join(stats, stats.c.customer_id == Customer.id)
                .where(Customer.tenant_id == tenant_id, Customer.id == customer_id)).one_or_none()
            if row is None:
                raise CustomerNotFound()
            a = Appointment
            query = select(a, Employee.name, Service.name).join(Employee, and_(Employee.id == a.employee_id, Employee.salon_id == salon_id))\
                .join(Service, and_(Service.id == a.service_id, Service.salon_id == salon_id)).where(
                    a.tenant_id == tenant_id, a.salon_id == salon_id, a.customer_id == customer_id)
            rows = session.execute(query.order_by(a.starts_at.desc(), a.id.desc()).offset(offset).limit(PAGE_SIZE + 1)).all()
            return {'customer': self._serialize(row[0], row), 'timezone': salon.timezone, 'page': page,
                'has_more': len(rows) > PAGE_SIZE, 'appointments': [
                    {'id': str(ap.id), 'starts_at': iso(ap.starts_at), 'ends_at': iso(ap.ends_at),
                     'employee_name': en, 'service_name': sn, 'status': ap.status,
                     'price': str(ap.price) if ap.price is not None else None, 'currency': ap.currency,
                     'source': ap.source} for ap, en, sn in rows[:PAGE_SIZE]]}

    def rename(self, token, tenant_id, salon_id, customer_id, data):
        name = customer_name(data['name'])
        with self.factory.begin() as session:
            _lock_actor(session, token).require_salon_management(tenant_id, salon_id)
            row = session.scalar(select(Customer).where(Customer.id == customer_id, Customer.tenant_id == tenant_id,
                self._has_booking(tenant_id, salon_id)).with_for_update(of=Customer).execution_options(populate_existing=True))
            if row is None:
                raise CustomerNotFound()
            if iso(row.updated_at) != data['version']:
                raise CustomerConflict()
            row.full_name = name
            row.updated_at = func.clock_timestamp()
            session.flush()
            return {'id': str(row.id)}
