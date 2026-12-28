"""Opt-in, bounded multi-channel sandbox runtime. No implicit channel discovery."""
import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from uuid import UUID

logger = logging.getLogger(__name__)
MAX_CHANNELS = 100


def parse_channel_ids(value: str | None) -> tuple[UUID, ...]:
    if value is None or not value.strip():
        return ()
    try:
        ids = tuple(UUID(part.strip()) for part in value.split(','))
    except ValueError:
        raise ValueError('Invalid RESERVIX_OUTBOX_CHANNEL_IDS') from None
    if len(ids) > MAX_CHANNELS or len(set(ids)) != len(ids):
        raise ValueError('Duplicate or too many channel IDs')
    return ids


def parse_concurrency(value: str) -> int:
    try:
        result = int(value)
    except (ValueError, TypeError):
        raise ValueError('Invalid multi-channel concurrency') from None
    if not 1 <= result <= 8:
        raise ValueError('Multi-channel concurrency must be 1..8')
    return result


@dataclass(frozen=True)
class ChannelPlan:
    channel_id: UUID
    reminders: bool


def validate_channels(*, session_factory, engine, channel_ids, outbox, reminders,
                      resolver, authenticator):
    from sqlalchemy import text
    from repositories.postgres import ChannelRepository
    if engine.url.get_backend_name() != 'postgresql' or engine.url.host not in {'localhost', '127.0.0.1', '::1'}:
        raise RuntimeError('Multi-channel mode requires local PostgreSQL')
    plans = []
    credentials = set()
    secrets = set()
    with session_factory.begin() as session:
        if session.scalar(text('SELECT current_database()')) != 'reservix_dev':
            raise RuntimeError('Multi-channel mode requires reservix_dev')
        repo = ChannelRepository(session)
        for channel_id in channel_ids:
            channel = repo.get_by_id(channel_id)
            if channel is None or channel.status != 'active' or channel.provider != 'whapi':
                raise RuntimeError(f'Active Whapi channel required: {channel_id}')
            if outbox:
                token = resolver.resolve(channel.credential_ref)
                secret = authenticator.environ.get(authenticator.variable_name(channel_id))
                if not authenticator.authenticate(channel_id, secret):
                    raise RuntimeError(f'Invalid webhook secret for channel {channel_id}')
                if token in credentials or secret in secrets:
                    raise RuntimeError('Each channel requires independent credentials and webhook secret')
                credentials.add(token)
                secrets.add(secret)
            pro = reminders and channel.channel_type == 'dedicated'
            if pro and len(repo.get_active_salons(channel_id)) != 1:
                raise RuntimeError(f'Pro channel requires one active salon: {channel_id}')
            plans.append(ChannelPlan(channel_id, pro))
    return tuple(plans)


@dataclass(frozen=True)
class ChannelJob:
    channel_id: UUID
    kind: str
    operation: object
    poll_seconds: float
    synchronous: bool = False
    drain: bool = False


async def run_job(job, stop, capacity):
    """One operation per channel/job at a time. A failed tick cannot kill peers."""
    while not stop.is_set():
        worked = False
        try:
            async with capacity:
                if stop.is_set():
                    break
                if job.synchronous:
                    worked = await asyncio.to_thread(job.operation)
                else:
                    worked = await job.operation()
        except Exception:
            # No exception text, payload, credentials or recipient identifiers.
            logger.error('Multi-channel tick failed kind=%s channel=%s', job.kind, job.channel_id)
        if job.drain and worked:
            # Yield and re-enter the semaphore queue, even with continuous backlog.
            await asyncio.sleep(0)
            continue
        if not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=job.poll_seconds)
            except TimeoutError:
                pass


async def run_group(jobs, stop, capacity):
    # TaskGroup makes an unexpected child termination visible to readiness.
    async with asyncio.TaskGroup() as group:
        for job in jobs:
            group.create_task(run_job(job, stop, capacity), name=f'{job.kind}:{job.channel_id}')


@asynccontextmanager
async def multi_channel_runtime(*, app, stop, engine, session_factory, channel_ids,
                                concurrency, outbox, reminders, reconciliation,
                                health, force_text, authenticator):
    import httpx
    from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
    from integrations.whatsapp.v2.gateway import WhatsAppGateway
    from integrations.whatsapp.v2.provider_factory import WhatsAppProviderFactory
    from services.postgres.runtime.outbox_worker import OutboxWorker
    from services.postgres.runtime.health_scheduler import HealthScheduler
    from services.postgres.runtime.reminder_scheduler import ReminderScheduler
    from services.postgres.runtime.reconciliation_scheduler import ReconciliationScheduler

    resolver = EnvironmentCredentialResolver()
    plans = await asyncio.to_thread(validate_channels, session_factory=session_factory,
        engine=engine, channel_ids=channel_ids, outbox=outbox, reminders=reminders,
        resolver=resolver, authenticator=authenticator)
    groups = {'outbox': [], 'health': [], 'reminder': [], 'reconciliation': []}
    capacity = asyncio.Semaphore(concurrency)
    tasks = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0), follow_redirects=False,
                                 trust_env=False, limits=httpx.Limits(max_connections=concurrency,
                                 max_keepalive_connections=concurrency)) as client:
        gateway = WhatsAppGateway(WhatsAppProviderFactory(client=client, credential_resolver=resolver))
        for plan in plans:
            cid = plan.channel_id
            if outbox:
                worker = OutboxWorker(session_factory=session_factory, gateway=gateway,
                    channel_id=cid, retry_http_429=False, force_text=force_text)
                groups['outbox'].append(ChannelJob(cid, 'outbox', worker.run_once,
                    worker.poll_seconds, drain=True))
            if health:
                worker = HealthScheduler(session_factory=session_factory, channel_id=cid)
                groups['health'].append(ChannelJob(cid, 'health', worker.run_once,
                    worker.poll_seconds, synchronous=True))
            if reconciliation:
                worker = ReconciliationScheduler(session_factory=session_factory, channel_id=cid)
                groups['reconciliation'].append(ChannelJob(cid, 'reconciliation', worker.run_once,
                    worker.poll_seconds, synchronous=True))
            if plan.reminders:
                worker = ReminderScheduler(session_factory=session_factory, channel_id=cid)
                await asyncio.to_thread(worker.validate_startup)
                groups['reminder'].append(ChannelJob(cid, 'reminder', worker.run_once, worker.poll_seconds))
        attrs = {'outbox': ('worker_task', 'outbox_enabled'),
                 'health': ('health_scheduler_task', 'health_scheduler_enabled'),
                 'reminder': ('reminder_task', 'reminders_enabled'),
                 'reconciliation': ('reconciliation_task', 'reconciliation_enabled')}
        try:
            for kind, jobs in groups.items():
                if jobs:
                    task = asyncio.create_task(run_group(jobs, stop, capacity), name=f'reservix-multi-{kind}')
                    tasks.append(task)
                    task_attr, enabled_attr = attrs[kind]
                    setattr(app.state, task_attr, task)
                    setattr(app.state, enabled_attr, True)
            logger.info('Multi-channel sandbox started channels=%s concurrency=%s', len(plans), concurrency)
            yield
        finally:
            stop.set()
            if tasks:
                results = await asyncio.gather(*tasks, return_exceptions=True)
                if any(isinstance(result, BaseException) for result in results):
                    logger.error('Multi-channel task terminated unexpectedly')
