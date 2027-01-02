"""P5 workload profiles; all traffic is synthetic."""
from dataclasses import dataclass
from math import ceil

@dataclass(frozen=True)
class CapacityProfile:
    salons: int
    users_per_channel: int
    booking_contenders: int
    outbox_per_channel: int
    concurrency: int
    drain_seconds: int = 180
    salons_per_channel: int = 6

    @property
    def channels(self):
        return ceil(self.salons / self.salons_per_channel)

PROFILES = {
    'smoke': CapacityProfile(2, 10, 4, 5, 4),
    'salons10': CapacityProfile(10, 60, 8, 20, 8),
    'salons20': CapacityProfile(20, 60, 8, 20, 12),
    'salons50': CapacityProfile(50, 60, 8, 20, 16),
    'salons100': CapacityProfile(100, 60, 8, 20, 24),
    'stress100': CapacityProfile(100, 240, 12, 30, 32),
}
MATRIX = tuple(PROFILES)
PERF_PORT = 55433
PERF_USER = 'reservix_perf'
PERF_PROJECT = 'reservix-v2-perf'
PERF_MARKER = 'reservix-perf-only-v1'


def validate_perf_url(url, environ):
    if (environ.get('RESERVIX_ENV') != 'development' or
            url.drivername != 'postgresql+psycopg' or url.host != '127.0.0.1' or
            url.port != PERF_PORT or url.username != PERF_USER or
            url.database != 'reservix_dev' or url.query or not url.password):
        raise RuntimeError('P5 requires its isolated performance database on 127.0.0.1:55433')
    if any(environ.get(key) for key in ('PGHOSTADDR','PGSERVICE','PGSERVICEFILE','PGOPTIONS','PGHOST','PGPORT','PGDATABASE','PGUSER')):
        raise RuntimeError('Unset PostgreSQL routing/options overrides before P5')


def profile_report(profile):
    return dict(salons_per_dataset=profile.salons, channels_per_dataset=profile.channels,
        salons_per_shared_channel=profile.salons_per_channel, webhook_users_per_channel=profile.users_per_channel,
        webhook_requests=profile.channels*(profile.users_per_channel+ceil(profile.users_per_channel/10)),
        booking_attempts=profile.salons*profile.booking_contenders,
        queued_messages=profile.channels*profile.outbox_per_channel,
        request_concurrency=profile.concurrency, baseline_outbox_concurrency=min(8,profile.concurrency), soak_outbox_concurrency=4)
