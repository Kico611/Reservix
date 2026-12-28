"""Preview eligible Pro reminders. No outbox writes or network calls yet."""
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session
from repositories.postgres import ChannelRepository, EmployeeRepository, ServiceRepository
from repositories.postgres.reminder_repository import ReminderRepository
from services.postgres.messaging.reminder_policy import eligible_due_at
from services.postgres.messaging.reminder_recipient import resolve_recipient
from messages.reminder_formatter import format_reminder


@dataclass(frozen=True)
class ReminderPreview:
    appointment_id: UUID
    channel_id: UUID
    due_at: datetime
    recipient_type: str
    recipient_value: str
    text: str


class ReminderService:
    def __init__(self, session: Session):
        self.repo = ReminderRepository(session)
        self.channels = ChannelRepository(session)
        self.services = ServiceRepository(session)
        self.employees = EmployeeRepository(session)

    def preview_due(self, *, channel_id: UUID, now: datetime, limit: int = 100,
                    _appointment_id: UUID | None = None,
                    _include_recorded: bool = False
                    ) -> list[ReminderPreview]:
        """Read-only snapshot, not authorization to send later."""
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError('Invalid batch size')
        salons = self.channels.get_active_salons(channel_id)
        if len(salons) != 1:
            return []
        active_ids = [salon.id for salon in salons]
        result = []
        after = None
        while len(result) < limit:
            page = self.repo.due_candidates(channel_id=channel_id, now=now,
                                            limit=limit, after=after,
                                            appointment_id=_appointment_id,
                                            include_recorded=_include_recorded)
            if not page:
                break
            for appointment, settings, salon, channel in page:
                due = eligible_due_at(
                    enabled=settings.enabled, lead_minutes=settings.lead_minutes,
                    channel_id=channel.id, channel_type=channel.channel_type,
                    channel_status=channel.status, active_salon_ids=active_ids,
                    salon_id=salon.id, appointment_channel_id=appointment.channel_id,
                    appointment_status=appointment.status, booked_at=appointment.created_at,
                    starts_at=appointment.starts_at, now=now)
                if due is None:
                    continue
                recipient = resolve_recipient(self.repo.recipient_identities(appointment))
                if recipient is None:
                    continue
                scope = (appointment.tenant_id, appointment.salon_id)
                service = self.services.get_by_id(*scope, appointment.service_id)
                employee = self.employees.get_by_id(*scope, appointment.employee_id)
                if service is None or employee is None:
                    continue
                result.append(ReminderPreview(
                    appointment.id, channel.id, due, *recipient,
                    format_reminder(salon_name=salon.name, service_name=service.name,
                                    employee_name=employee.name, starts_at=appointment.starts_at,
                                    timezone_name=salon.timezone)))
                if len(result) == limit:
                    return result
            last = page[-1][0]
            after = (last.starts_at, last.id)
            if len(page) < limit:
                break
        return result

    def preview_one(self, *, channel_id: UUID, appointment_id: UUID, now: datetime,
                    include_recorded: bool = False) -> ReminderPreview | None:
        """Targeted revalidation, not a substitute for transactional enqueue."""
        previews = self.preview_due(channel_id=channel_id, now=now, limit=1,
                                    _appointment_id=appointment_id,
                                    _include_recorded=include_recorded)
        return previews[0] if previews else None
