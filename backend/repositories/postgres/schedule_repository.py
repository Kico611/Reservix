from datetime import date, time, datetime, timezone
from uuid import UUID

from sqlalchemy import select, delete
from sqlalchemy.orm import Session

from models import (
    Employee,
    Salon,
    WorkingHours,
    ScheduleOverride,
    TimeBlock,
)


class ScheduleRepository:

    BLOCK_TYPES = {
        "break",
        "vacation",
        "sick_leave",
        "personal",
        "other"
    }

    def __init__(self, session: Session):
        self.session = session

    def _get_employee(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        lock: bool = False
    ) -> Employee | None:

        stmt = (
            select(Employee)
            .join(
                Salon,
                Salon.id == Employee.salon_id
            )
            .where(
                Salon.tenant_id == tenant_id,
                Employee.salon_id == salon_id,
                Employee.id == employee_id
            )
        )

        if lock:
            stmt = stmt.with_for_update(of=Employee)

        return self.session.scalars(
            stmt
        ).one_or_none()

    @staticmethod
    def _validate_day(day_of_week: int):

        if not 0 <= day_of_week <= 6:
            raise ValueError("Invalid day of week")

    @staticmethod
    def _validate_working_interval(
        start_time: time,
        end_time: time
    ):

        if (
            start_time.tzinfo is not None
            or end_time.tzinfo is not None
        ):
            raise ValueError(
                "Working hours must use local time"
            )

        if start_time >= end_time:
            raise ValueError("Invalid working hours")

    @staticmethod
    def _validate_datetime_interval(
        starts_at: datetime,
        ends_at: datetime
    ) -> tuple[datetime, datetime]:

        if (
            starts_at.utcoffset() is None
            or ends_at.utcoffset() is None
        ):
            raise ValueError(
                "Timezone-aware datetimes are required"
            )

        starts_at = starts_at.astimezone(timezone.utc)
        ends_at = ends_at.astimezone(timezone.utc)

        if starts_at >= ends_at:
            raise ValueError("Invalid datetime interval")

        return starts_at, ends_at

    def get_working_hours(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        day_of_week: int | None = None
    ) -> list[WorkingHours]:

        if day_of_week is not None:
            self._validate_day(day_of_week)

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id
        )

        if employee is None:
            return []

        stmt = select(WorkingHours).where(
            WorkingHours.employee_id == employee_id
        )

        if day_of_week is not None:
            stmt = stmt.where(
                WorkingHours.day_of_week == day_of_week
            )

        stmt = stmt.order_by(
            WorkingHours.day_of_week,
            WorkingHours.start_time
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def replace_working_hours(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        day_of_week: int,
        intervals: list[tuple[time, time]]
    ) -> list[WorkingHours]:

        self._validate_day(day_of_week)

        for start_time, end_time in intervals:
            self._validate_working_interval(
                start_time,
                end_time
            )

        intervals = sorted(
            intervals,
            key=lambda interval: interval[0]
        )

        # Provjera preklapanja smjena
        for index in range(1, len(intervals)):

            previous_end = intervals[index - 1][1]
            current_start = intervals[index][0]

            if current_start < previous_end:
                raise ValueError(
                    "Working hours overlap"
                )

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id,
            lock=True
        )

        if employee is None:
            raise ValueError("Employee not found")

        # Uklanjanje prethodnog rasporeda za taj dan
        self.session.execute(
            delete(WorkingHours).where(
                WorkingHours.employee_id == employee_id,
                WorkingHours.day_of_week == day_of_week
            )
        )

        records = [
            WorkingHours(
                employee_id=employee_id,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time
            )
            for start_time, end_time in intervals
        ]

        self.session.add_all(records)
        self.session.flush()

        return records

    def get_override(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        target_date: date
    ) -> ScheduleOverride | None:

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id
        )

        if employee is None:
            return None

        stmt = select(ScheduleOverride).where(
            ScheduleOverride.employee_id == employee_id,
            ScheduleOverride.date == target_date
        )

        return self.session.scalars(
            stmt
        ).one_or_none()

    def list_overrides(
        self, tenant_id: UUID, salon_id: UUID, employee_id: UUID,
        start_date: date, end_date: date,
    ) -> list[ScheduleOverride]:
        """One tenant-scoped query for all overrides in an inclusive date range."""
        if start_date > end_date:
            raise ValueError("Invalid override date range")
        stmt = (select(ScheduleOverride)
                .join(Employee, Employee.id == ScheduleOverride.employee_id)
                .join(Salon, Salon.id == Employee.salon_id)
                .where(Salon.tenant_id == tenant_id,
                       Employee.salon_id == salon_id,
                       Employee.id == employee_id,
                       ScheduleOverride.date.between(start_date, end_date))
                .order_by(ScheduleOverride.date))
        return list(self.session.scalars(stmt).all())

    def set_override(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        target_date: date,
        start_time: time | None = None,
        end_time: time | None = None,
        is_day_off: bool = False,
        reason: str | None = None
    ) -> ScheduleOverride:

        if is_day_off:

            if start_time is not None or end_time is not None:
                raise ValueError(
                    "Day off cannot contain working hours"
                )

        else:

            if start_time is None or end_time is None:
                raise ValueError(
                    "Working hours are required"
                )

            self._validate_working_interval(
                start_time,
                end_time
            )

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id,
            lock=True
        )

        if employee is None:
            raise ValueError("Employee not found")

        override = self.get_override(
            tenant_id,
            salon_id,
            employee_id,
            target_date
        )

        if override is None:

            override = ScheduleOverride(
                employee_id=employee_id,
                date=target_date
            )

            self.session.add(override)

        override.start_time = start_time
        override.end_time = end_time
        override.is_day_off = is_day_off
        override.reason = reason
        override.extra_intervals = None

        self.session.flush()

        return override

    def delete_override(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        target_date: date
    ) -> bool:

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id,
            lock=True
        )

        if employee is None:
            return False

        override = self.get_override(
            tenant_id,
            salon_id,
            employee_id,
            target_date
        )

        if override is None:
            return False

        self.session.delete(override)
        self.session.flush()

        return True

    def list_time_blocks(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        starts_at: datetime,
        ends_at: datetime
    ) -> list[TimeBlock]:

        starts_at, ends_at = (
            self._validate_datetime_interval(
                starts_at,
                ends_at
            )
        )

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id
        )

        if employee is None:
            return []

        stmt = (
            select(TimeBlock)
            .where(
                TimeBlock.employee_id == employee_id,
                TimeBlock.starts_at < ends_at,
                TimeBlock.ends_at > starts_at
            )
            .order_by(
                TimeBlock.starts_at,
                TimeBlock.id
            )
        )

        return list(
            self.session.scalars(stmt).all()
        )

    def create_time_block(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        starts_at: datetime,
        ends_at: datetime,
        block_type: str,
        reason: str | None = None
    ) -> TimeBlock:

        starts_at, ends_at = (
            self._validate_datetime_interval(
                starts_at,
                ends_at
            )
        )

        if block_type not in self.BLOCK_TYPES:
            raise ValueError("Invalid block type")

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id,
            lock=True
        )

        if employee is None:
            raise ValueError("Employee not found")

        block = TimeBlock(
            employee_id=employee_id,
            starts_at=starts_at,
            ends_at=ends_at,
            block_type=block_type,
            reason=reason
        )

        self.session.add(block)
        self.session.flush()

        return block

    def delete_time_block(
        self,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        block_id: UUID
    ) -> bool:

        employee = self._get_employee(
            tenant_id,
            salon_id,
            employee_id,
            lock=True
        )

        if employee is None:
            return False

        stmt = select(TimeBlock).where(
            TimeBlock.id == block_id,
            TimeBlock.employee_id == employee_id
        )

        block = self.session.scalars(
            stmt
        ).one_or_none()

        if block is None:
            return False

        self.session.delete(block)
        self.session.flush()

        return True