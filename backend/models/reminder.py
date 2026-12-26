"""Opt-in reminder settings and durable one-reminder-per-appointment ledger."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime,
                        ForeignKey, Integer, PrimaryKeyConstraint, Uuid, UniqueConstraint, func, text)
from sqlalchemy.schema import conv
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


class SalonReminderSettings(Base):
    __tablename__ = "salon_reminder_settings"
    __table_args__ = (
        PrimaryKeyConstraint("salon_id", name=conv("pk_salon_reminder_settings")),
        CheckConstraint("lead_minutes BETWEEN 60 AND 10080",
                        name=conv("ck_salon_reminder_settings_lead_minutes")),
    )

    salon_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("salons.id", ondelete="CASCADE",
                         name=conv("fk_salon_reminder_settings_salon_id_salons")), primary_key=True,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    lead_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1440"))


class AppointmentReminder(Base):
    """Insert only in the same transaction as its outbox message.

    Keep the ledger when an old outbox record is removed. Delivery state belongs
    to the outbox; an unknown result must not produce a second reminder.
    """
    __tablename__ = "appointment_reminders"
    __table_args__ = (
        PrimaryKeyConstraint("appointment_id", name=conv("pk_appointment_reminders")),
        UniqueConstraint("outbox_message_id", name=conv("uq_appointment_reminders_outbox_message_id")),
    )

    appointment_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("appointments.id", ondelete="CASCADE",
                         name=conv("fk_appointment_reminders_appointment_id_appointments")), primary_key=True,
    )
    channel_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("whatsapp_channels.id", ondelete="RESTRICT",
                         name=conv("fk_appointment_reminders_channel_id_whatsapp_channels")), nullable=False,
    )
    outbox_message_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("outbound_messages.id", ondelete="SET NULL",
                               name=conv("fk_appointment_reminders_outbox_message_id_outbound_messages")), nullable=True,
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    enqueued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp(),
    )
