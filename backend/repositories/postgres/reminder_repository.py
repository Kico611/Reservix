"""Read-only due-reminder selection; enqueue/dispatch is a separate phase."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import Appointment, CustomerIdentity, Salon, SalonChannel, Tenant, WhatsAppChannel
from models.reminder import AppointmentReminder, SalonReminderSettings
from services.postgres.messaging.reminder_policy import CATCH_UP, MIN_LEAD_MINUTES, MAX_LEAD_MINUTES


class ReminderRepository:
    def __init__(self, session: Session):
        self.session = session

    def due_candidates(self, *, channel_id: UUID, now: datetime, limit: int = 100,
                       after: tuple[datetime, UUID] | None = None,
                       appointment_id: UUID | None = None,
                       include_recorded: bool = False):
        """Return a bounded page; caller must revalidate before any eventual enqueue."""
        if now.utcoffset() is None:
            raise ValueError('Timezone-aware clock required')
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError('Invalid batch size')
        now = now.astimezone(timezone.utc)
        a, s = Appointment, SalonReminderSettings
        # PostgreSQL make_interval(years, months, weeks, days, hours, mins).
        due = a.starts_at - func.make_interval(0, 0, 0, 0, 0, s.lead_minutes)
        recorded = select(AppointmentReminder.appointment_id).where(
            AppointmentReminder.appointment_id == a.id).correlate(a).exists()
        stmt = (select(a, s, Salon, WhatsAppChannel).select_from(a)
                .join(s, s.salon_id == a.salon_id)
                .join(Salon, (Salon.id == a.salon_id) & (Salon.tenant_id == a.tenant_id))
                .join(Tenant, Tenant.id == a.tenant_id)
                .join(WhatsAppChannel, WhatsAppChannel.id == a.channel_id)
                .join(SalonChannel, (SalonChannel.channel_id == a.channel_id)
                      & (SalonChannel.salon_id == a.salon_id))
                .where(a.channel_id == channel_id, a.source == 'whatsapp',
                       a.status == 'confirmed', s.enabled.is_(True),
                       s.lead_minutes.between(MIN_LEAD_MINUTES, MAX_LEAD_MINUTES),
                       Salon.is_active.is_(True), Tenant.status == 'active',
                       SalonChannel.is_active.is_(True),
                       WhatsAppChannel.channel_type == 'dedicated',
                       WhatsAppChannel.status == 'active',
                       a.starts_at >= now + timedelta(minutes=MIN_LEAD_MINUTES) - CATCH_UP,
                       a.starts_at <= now + timedelta(minutes=MAX_LEAD_MINUTES),
                       due <= now, due >= now - CATCH_UP,
                       a.created_at <= due))
        if not include_recorded:
            stmt = stmt.where(~recorded)
        if appointment_id is not None:
            stmt = stmt.where(a.id == appointment_id)
        if after is not None:
            start, appointment_id = after
            stmt = stmt.where((a.starts_at > start) |
                              ((a.starts_at == start) & (a.id > appointment_id)))
        return list(self.session.execute(stmt.order_by(a.starts_at, a.id).limit(limit)
                    .execution_options(populate_existing=True)).all())

    def recipient_identities(self, appointment):
        """Only identities belonging to this customer, tenant and original channel."""
        i = CustomerIdentity
        stmt = select(i.identifier_type, i.identifier_value).where(
            i.tenant_id == appointment.tenant_id,
            i.customer_id == appointment.customer_id,
            i.channel_id == appointment.channel_id,
        )
        return list(self.session.execute(stmt).all())
