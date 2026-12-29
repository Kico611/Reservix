from __future__ import annotations

import logging

from dataclasses import dataclass
from datetime import date, time, datetime, timedelta, timezone
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo

from services.postgres.booking.slot_packing import packed_intervals, exact_interval

if TYPE_CHECKING:
    from repositories.postgres import (
        SalonRepository,
        ServiceRepository,
        ScheduleRepository,
        AppointmentRepository,
    )


logger = logging.getLogger(__name__)

Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class AvailableSlot:

    tenant_id: UUID
    salon_id: UUID
    employee_id: UUID
    employee_name: str
    service_id: UUID
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int
    price: Decimal | None
    currency: str
    timezone_name: str

    @property
    def local_start(self) -> datetime:
        return self.starts_at.astimezone(
            ZoneInfo(self.timezone_name)
        )

    @property
    def local_end(self) -> datetime:
        return self.ends_at.astimezone(
            ZoneInfo(self.timezone_name)
        )


def to_utc(value: datetime) -> datetime:

    if value.utcoffset() is None:
        raise ValueError(
            "Timezone-aware datetime is required"
        )

    return value.astimezone(timezone.utc)


def merge_intervals(
    intervals: list[Interval]
) -> list[Interval]:

    normalized = []

    for start, end in intervals:

        start = to_utc(start)
        end = to_utc(end)

        if start >= end:
            raise ValueError("Invalid interval")

        normalized.append((start, end))

    normalized.sort(key=lambda interval: interval[0])

    merged: list[Interval] = []

    for start, end in normalized:

        if not merged:
            merged.append((start, end))
            continue

        previous_start, previous_end = merged[-1]

        if start <= previous_end:

            merged[-1] = (
                previous_start,
                max(previous_end, end)
            )

        else:
            merged.append((start, end))

    return merged


def local_datetime_to_utc(
    target_date: date,
    target_time: time,
    salon_timezone: ZoneInfo
) -> datetime | None:

    naive_datetime = datetime.combine(
        target_date,
        target_time
    )

    candidates = set()

    # Provjera oba moguca UTC offseta kod DST promjena
    for fold in (0, 1):

        local_datetime = naive_datetime.replace(
            tzinfo=salon_timezone,
            fold=fold
        )

        utc_datetime = local_datetime.astimezone(
            timezone.utc
        )

        roundtrip = utc_datetime.astimezone(
            salon_timezone
        ).replace(tzinfo=None)

        if roundtrip == naive_datetime:
            candidates.add(utc_datetime)

    # Nepostojece ili dvosmisleno lokalno vrijeme
    if len(candidates) != 1:
        return None

    return candidates.pop()


def generate_free_intervals(
    *,
    working_intervals: list[Interval],
    busy_intervals: list[Interval],
    duration_minutes: int,
    step_minutes: int,
    not_before: datetime
) -> list[Interval]:

    if duration_minutes <= 0:
        raise ValueError("Invalid service duration")

    if step_minutes <= 0:
        raise ValueError("Invalid slot step")

    not_before = to_utc(not_before)

    duration = timedelta(minutes=duration_minutes)
    step = timedelta(minutes=step_minutes)

    working = merge_intervals(working_intervals)
    busy = merge_intervals(busy_intervals)

    available = []
    busy_index = 0

    for working_start, working_end in working:

        current = working_start

        # Preskakanje pocetaka termina u proslosti.
        # Zadrzavamo razmak izmedju termina.
        if current < not_before:

            difference = not_before - current
            steps_to_skip = difference // step

            current += steps_to_skip * step

            if current < not_before:
                current += step

        while current + duration <= working_end:

            slot_end = current + duration

            # Preskakanje blokada koje su vec zavrsile
            while (
                busy_index < len(busy)
                and busy[busy_index][1] <= current
            ):
                busy_index += 1

            overlaps = (
                busy_index < len(busy)
                and busy[busy_index][0] < slot_end
                and busy[busy_index][1] > current
            )

            if not overlaps:
                available.append(
                    (current, slot_end)
                )

            current += step

    return available


class AvailabilityService:

    DEFAULT_STEP_MINUTES = 15
    MAX_SEARCH_DAYS = 31

    def __init__(
        self,
        salon_repository: SalonRepository,
        service_repository: ServiceRepository,
        schedule_repository: ScheduleRepository,
        appointment_repository: AppointmentRepository
    ):

        self.salon_repository = salon_repository
        self.service_repository = service_repository
        self.schedule_repository = schedule_repository
        self.appointment_repository = appointment_repository

    def _get_working_intervals(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        employee_id: UUID,
        start_date: date,
        end_date: date,
        salon_timezone: ZoneInfo,
        published=None,
    ) -> list[Interval]:

        weekly_hours = (
            self.schedule_repository.get_working_hours(
                tenant_id,
                salon_id,
                employee_id
            )
        )

        hours_by_day: dict[
            int, list[tuple[time, time]]
        ] = {}

        for record in weekly_hours:

            hours_by_day.setdefault(
                record.day_of_week,
                []
            ).append(
                (
                    record.start_time,
                    record.end_time
                )
            )

        overrides = {
            record.date: record
            for record in self.schedule_repository.list_overrides(
                tenant_id, salon_id, employee_id, start_date, end_date
            )
        }
        intervals = []
        current_date = start_date

        from services.postgres.booking.publication_policy import allows_day
        while current_date <= end_date:

            if not allows_day(published, current_date):
                current_date += timedelta(days=1)
                continue
            override = overrides.get(current_date)

            if override is not None:

                if override.is_day_off:

                    current_date += timedelta(days=1)
                    continue

                from services.postgres.booking.working_hours_policy import local_override_intervals
                local_intervals = local_override_intervals(override)

            else:

                local_intervals = hours_by_day.get(
                    current_date.weekday(),
                    []
                )

            for start_time, end_time in local_intervals:

                if start_time is None or end_time is None:
                    continue

                starts_at = local_datetime_to_utc(
                    current_date,
                    start_time,
                    salon_timezone
                )

                ends_at = local_datetime_to_utc(
                    current_date,
                    end_time,
                    salon_timezone
                )

                if (
                    starts_at is None
                    or ends_at is None
                    or starts_at >= ends_at
                ):

                    logger.warning(
                        "Skipping invalid local working interval "
                        "for employee %s on %s",
                        employee_id,
                        current_date
                    )

                    continue

                intervals.append(
                    (starts_at, ends_at)
                )

            current_date += timedelta(days=1)

        return merge_intervals(intervals)

    def get_available_slots(
        self,
        *,
        tenant_id: UUID,
        salon_id: UUID,
        service_id: UUID,
        start_date: date,
        end_date: date | None = None,
        employee_id: UUID | None = None,
        step_minutes: int = DEFAULT_STEP_MINUTES,
        now: datetime | None = None,
        packed: bool = False,
        exact_start: datetime | None = None,
        lock_publication: bool = False,
    ) -> list[AvailableSlot]:

        if end_date is None:
            end_date = start_date

        if start_date > end_date:
            raise ValueError("Invalid date range")

        if (
            end_date - start_date
        ).days + 1 > self.MAX_SEARCH_DAYS:

            raise ValueError(
                "Maximum search range is 31 days"
            )

        if not 1 <= step_minutes <= 1440:
            raise ValueError("Invalid slot step")
        if packed and exact_start is not None:
            raise ValueError("Packed and exact availability are mutually exclusive")
        if exact_start is not None:
            exact_start = to_utc(exact_start)

        if now is None:
            now = datetime.now(timezone.utc)

        now = to_utc(now)

        salon = self.salon_repository.get_by_id(
            tenant_id,
            salon_id
        )

        if salon is None or not salon.is_active:
            return []

        salon_timezone = ZoneInfo(salon.timezone)

        local_today = now.astimezone(
            salon_timezone
        ).date()

        # Ne pretrazujemo prosle datume
        start_date = max(
            start_date,
            local_today
        )

        if start_date > end_date:
            return []

        from services.postgres.booking.publication_policy import published_weeks
        published = published_weeks(self.salon_repository.session, tenant_id, salon_id, start_date, end_date, lock=lock_publication)
        if published == set():
            return []

        employee_options = (
            self.service_repository
            .list_employees_for_service(
                tenant_id,
                salon_id,
                service_id
            )
        )

        # Ako je korisnik odabrao konkretnog djelatnika
        if employee_id is not None:

            employee_options = [
                option
                for option in employee_options
                if option.employee_id == employee_id
            ]

        available_slots: list[AvailableSlot] = []

        for option in employee_options:

            working_intervals = (
                self._get_working_intervals(
                    tenant_id=tenant_id,
                    salon_id=salon_id,
                    employee_id=option.employee_id,
                    start_date=start_date,
                    end_date=end_date,
                    salon_timezone=salon_timezone,
                    published=published,
                )
            )

            if not working_intervals:
                continue

            range_start = working_intervals[0][0]
            range_end = working_intervals[-1][1]

            if range_end <= now:
                continue

            # Dohvacanje svih rezervacija u rasponu
            busy_intervals = (
                self.appointment_repository
                .list_busy_intervals(
                    tenant_id,
                    salon_id,
                    option.employee_id,
                    range_start,
                    range_end
                )
            )

            # Dohvacanje pauza, odmora i ostalih blokada
            time_blocks = (
                self.schedule_repository.list_time_blocks(
                    tenant_id,
                    salon_id,
                    option.employee_id,
                    range_start,
                    range_end
                )
            )

            blocked_intervals = (
                busy_intervals
                + [
                    (block.starts_at, block.ends_at)
                    for block in time_blocks
                ]
            )

            if packed or exact_start is not None:
                working = merge_intervals(working_intervals)
                busy = merge_intervals(blocked_intervals)
                if exact_start is not None:
                    free_intervals = exact_interval(
                        working, busy, option.duration_minutes, now, exact_start
                    )
                else:
                    free_intervals = packed_intervals(
                        working, busy, option.duration_minutes, now
                    )
            else:
                free_intervals = generate_free_intervals(
                    working_intervals=working_intervals,
                    busy_intervals=blocked_intervals,
                    duration_minutes=option.duration_minutes,
                    step_minutes=step_minutes,
                    not_before=now
                )

            for starts_at, ends_at in free_intervals:

                available_slots.append(
                    AvailableSlot(
                        tenant_id=tenant_id,
                        salon_id=salon_id,
                        employee_id=option.employee_id,
                        employee_name=option.employee_name,
                        service_id=service_id,
                        starts_at=starts_at,
                        ends_at=ends_at,
                        duration_minutes=(
                            option.duration_minutes
                        ),
                        price=option.price,
                        currency=salon.currency,
                        timezone_name=salon.timezone
                    )
                )

        available_slots.sort(
            key=lambda slot: (
                slot.starts_at,
                slot.employee_name,
                slot.employee_id
            )
        )

        return available_slots