"""Local wall-clock intervals; the standard week and dated exceptions share one policy."""
from datetime import date, time, timedelta
import re

MAX_INTERVALS = 8


def parse_intervals(value):
    if not isinstance(value, list) or len(value) > MAX_INTERVALS:
        raise ValueError('Invalid intervals')
    result = []
    for pair in value:
        if not isinstance(pair, list) or len(pair) != 2 or any(
            not isinstance(t, str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9](?:\.[0-9]{1,6})?)?', t) for t in pair
        ):
            raise ValueError('Invalid local time')
        start, end = map(time.fromisoformat, pair)
        if start >= end:
            raise ValueError('Invalid interval')
        result.append((start, end))
    result.sort()
    if any(a[1] > b[0] for a,b in zip(result,result[1:])):
        raise ValueError('Overlapping intervals')
    return result


def encode_intervals(intervals):
    def stamp(t):
        return t.isoformat(timespec='minutes') if not t.second and not t.microsecond else t.isoformat()
    return [[stamp(a),stamp(b)] for a,b in sorted(intervals)]


def local_override_intervals(override):
    if override.is_day_off:
        return []
    first = [(override.start_time, override.end_time)]
    extra = getattr(override, 'extra_intervals', None)
    if extra is not None:
        # Corrupt persisted data must fail closed, never expose a free gap.
        return parse_intervals(encode_intervals(first) + extra)
    return first


def monday(day):
    if not date(2000,1,3) <= day <= date(2100,12,24):
        raise ValueError('Invalid date')
    return day - timedelta(days=day.weekday())


def parse_week(value, *, allow_inherit):
    if not isinstance(value,list) or len(value)!=7:
        raise ValueError('Seven days required')
    return [None if row is None and allow_inherit else parse_intervals(row) for row in value]
