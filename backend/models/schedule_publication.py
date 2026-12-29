"""Salon-wide publication of a local calendar week."""
from datetime import date, datetime
from uuid import UUID
from sqlalchemy import Date, DateTime, ForeignKey, Uuid, func, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from core.database import Base

class SchedulePublication(Base):
    __tablename__ = 'schedule_publications'
    __table_args__ = (CheckConstraint('EXTRACT(ISODOW FROM week_start) = 1', name='monday_start'),)
    salon_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey('salons.id', ondelete='CASCADE'), primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
