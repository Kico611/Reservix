"""Bounded synthetic benchmark profiles and summary statistics."""
from dataclasses import dataclass
from collections import Counter
import math


@dataclass(frozen=True)
class Profile:
    channels: int
    users_per_channel: int
    booking_contenders: int
    outbox_per_channel: int
    concurrency: int
    drain_seconds: int


PROFILES = {
    'smoke': Profile(2, 15, 4, 10, 4, 90),
    'load': Profile(10, 100, 8, 40, 16, 120),
    'stress': Profile(12, 330, 12, 75, 32, 180),
}


def percentile(values, quantile):
    if not 0 < quantile <= 1:
        raise ValueError('Invalid quantile')
    values = sorted(values)
    return round(values[math.ceil(len(values)*quantile)-1], 3) if values else None


def summarize(samples, wall_seconds):
    # samples are (outcome, milliseconds), including rejected requests.
    durations = [ms for _, ms in samples]
    return {'operations': len(samples), 'outcomes': dict(Counter(k for k, _ in samples)),
            'wall_seconds': round(wall_seconds, 3),
            'operations_per_second': round(len(samples)/wall_seconds, 2) if wall_seconds > 0 else None,
            'latency_ms': {f'p{n}': percentile(durations, n/100) for n in (50, 95, 99)},
            'max_ms': round(max(durations), 3) if durations else None}
