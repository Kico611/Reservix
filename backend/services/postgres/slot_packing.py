"""Work on merged, ordered UTC intervals supplied by AvailabilityService."""
from datetime import timedelta


def free_segments(working, busy):
    """Subtract merged busy intervals from merged working intervals."""
    index = 0
    for start, end in working:
        cursor = start
        while index < len(busy) and busy[index][1] <= cursor:
            index += 1
        pos = index
        while pos < len(busy) and busy[pos][0] < end:
            blocked_start, blocked_end = busy[pos]
            if cursor < blocked_start:
                yield cursor, min(end, blocked_start)
            cursor = max(cursor, blocked_end)
            if cursor >= end:
                break
            pos += 1
        if cursor < end:
            yield cursor, end
        index = pos


def packed_intervals(working, busy, duration_minutes, not_before):
    """Pack from each free segment's start; keep stable minute-aligned starts."""
    if duration_minutes <= 0:
        raise ValueError('Invalid service duration')
    duration = timedelta(minutes=duration_minutes)
    result = []
    for start, end in free_segments(working, busy):
        current = start.replace(second=0, microsecond=0)
        if current < start:
            current += timedelta(minutes=1)
        if current < not_before:
            current += ((not_before - current) // duration) * duration
            if current < not_before:
                current += duration
        while current + duration <= end:
            result.append((current, current + duration))
            current += duration
    return result


def exact_interval(working, busy, duration_minutes, not_before, starts_at):
    """Validate an already offered start against current free space, not a grid."""
    if duration_minutes <= 0:
        raise ValueError('Invalid service duration')
    if starts_at < not_before or starts_at.second or starts_at.microsecond:
        return []
    ends_at = starts_at + timedelta(minutes=duration_minutes)
    for start, end in free_segments(working, busy):
        if start <= starts_at and ends_at <= end:
            return [(starts_at, ends_at)]
    return []
