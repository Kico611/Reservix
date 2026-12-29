"""Time-zone aware daily schedule metrics, independent of storage."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from services.postgres.booking.availability_service import merge_intervals, local_datetime_to_utc


def day_bounds(day, zone):
    return tuple(datetime.combine(d, time.min, tzinfo=zone).astimezone(timezone.utc)
                 for d in (day, day + timedelta(days=1)))


def working_intervals(day, zone, weekly, override):
    if override is not None:
        from services.postgres.booking.working_hours_policy import local_override_intervals
        local = local_override_intervals(override)
    else:
        local = [(row.start_time, row.end_time) for row in weekly]
    result = []
    for start, end in local:
        if start is None or end is None:
            continue
        a, b = local_datetime_to_utc(day, start, zone), local_datetime_to_utc(day, end, zone)
        if a is not None and b is not None and a < b:
            result.append((a, b))
    return merge_intervals(result)


def subtract(intervals, blocked):
    result = []
    blocked = merge_intervals(blocked)
    for start, end in merge_intervals(intervals):
        cursor = start
        for a, b in blocked:
            if b <= cursor:
                continue
            if a >= end:
                break
            if a > cursor:
                result.append((cursor, min(a, end)))
            cursor = max(cursor, b)
            if cursor >= end:
                break
        if cursor < end:
            result.append((cursor, end))
    return result


def seconds(intervals):
    return sum((b - a).total_seconds() for a, b in intervals)


def capacity(working, blocks, appointments, now):
    net = subtract(working, blocks)
    free = subtract(net, appointments)
    total = seconds(net)
    busy = total - seconds(free)
    remaining = seconds([(max(a, now), b) for a, b in free if b > now])
    return total, busy, remaining
