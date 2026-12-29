"""A single publication gate for all new reservations and moves."""
from datetime import timedelta


def week_start(day):
    return day - timedelta(days=day.weekday())


def allows_day(published, day):
    return published is None or week_start(day) in published


def published_weeks(session, tenant_id, salon_id, first, last, *, lock=False):
    from sqlalchemy import select
    from models import Salon, SchedulePublication
    # Read the column, not the ORM identity map. A shared row lock during
    # actual booking/move serializes with mode changes and publication writes.
    stmt=select(Salon.manual_schedule_publication).where(Salon.id==salon_id, Salon.tenant_id==tenant_id, Salon.is_active.is_(True))
    if lock:
        stmt=stmt.with_for_update(read=True,of=Salon)
    manual=session.scalar(stmt)
    if manual is None:
        return set()
    if not manual:
        return None
    return set(session.scalars(select(SchedulePublication.week_start).where(
        SchedulePublication.salon_id==salon_id,
        SchedulePublication.week_start.between(week_start(first),week_start(last)))))
