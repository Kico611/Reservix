"""Opt-in local, allowlisted Outbox supervisor. No status changes or provider probes.
Only one application process may use this mode. Existing static mode is unchanged.
"""
import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from dataclasses import dataclass
from services.postgres.runtime.dynamic_supervisor_lease import SupervisorLease, owns_lock

logger = logging.getLogger(__name__)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


@dataclass
class RunningJob:
    stop: asyncio.Event
    task: asyncio.Task
    fingerprint: tuple


class DynamicSupervisor:
    def __init__(self, ids, load, worker_factory, *, concurrency=4, scan_seconds=3, kind='outbox', lease=None, clock=time.monotonic):
        self.lease = lease
        self.clock = clock
        self.last_scan_at = None
        self.last_tick_mono = {}
        self.kind = kind
        self.siblings = {}
        if not ids or len(set(ids)) != len(ids) or len(ids) > 100:
            raise ValueError('Explicit unique channel allowlist required')
        if not 1 <= concurrency <= 8 or scan_seconds <= 0:
            raise ValueError('Invalid supervisor settings')
        self.ids = tuple(ids)
        self.load = load
        self.worker_factory = worker_factory
        self.capacity = asyncio.Semaphore(concurrency)
        self.scan_seconds = scan_seconds
        self.jobs = {}
        self.states = {cid: {'status':'waiting', 'last_tick_at':None} for cid in ids}
        self.scan_ok = False

    def snapshot(self):
        result = {str(cid):dict(state) for cid,state in self.states.items()}
        if self.siblings:
            for cid, state in result.items():
                state['schedulers'] = {name: dict(group.states[original])
                    for name, group in self.siblings.items()
                    for original in group.ids if str(original) == cid}
        return result

    def admission_ok(self):
        return self.lease is None or self.lease.valid()

    def tick_fresh(self, cid):
        last = self.last_tick_mono.get(cid)
        return last is not None and self.clock() - last < 180.0

    def scan_fresh(self):
        return (self.scan_ok and self.last_scan_at is not None
                and self.clock() - self.last_scan_at < max(30.0, 3 * self.scan_seconds))

    def all_scans_ok(self):
        return self.admission_ok() and self.scan_ok and all(group.scan_ok for group in self.siblings.values())

    def fence_jobs(self):
        self.scan_ok = False
        for cid, job in self.jobs.items():
            job.stop.set()
            self.state(cid, 'stopping')

    def state(self, cid, status, *, reset=False):
        if reset:
            self.last_tick_mono.pop(cid, None)
        last = None if reset else self.states[cid]['last_tick_at']
        self.states[cid] = {'status':status,'last_tick_at':last}

    async def _run(self, cid, worker, stop):
        while not stop.is_set() and self.admission_ok():
            worked = False
            try:
                async with self.capacity:
                    if stop.is_set() or not self.admission_ok():
                        break
                    worked = await worker.run_once()
                if not stop.is_set():
                    self.last_tick_mono[cid] = self.clock()
                    self.states[cid] = {'status':'running','last_tick_at':timestamp()}
            except Exception:
                if not stop.is_set():
                    self.state(cid,'worker_error')
                logger.error('Dynamic tick failed kind=%s channel=%s',self.kind,cid)
            if worked:
                await asyncio.sleep(0)
            elif not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(),timeout=worker.poll_seconds)
                except TimeoutError:
                    pass

    async def reconcile(self):
        if not self.admission_ok():
            self.fence_jobs()
            return
        try:
            started = self.clock()
            desired = await asyncio.to_thread(self.load)
            self.last_scan_at = started
            self.scan_ok = True
        except Exception:
            # Do not continue claiming indefinitely after a failed discovery.
            self.scan_ok = False
            desired = {cid:('discovery_error',None) for cid in self.ids}
            logger.error('Dynamic channel discovery failed')
        if not self.admission_ok():
            self.fence_jobs()
            return
        for cid in self.ids:
            if not self.admission_ok():
                self.fence_jobs()
                return
            status, fingerprint = desired.get(cid, ('not_found',None))
            job = self.jobs.get(cid)
            if job is not None and (status != 'eligible' or fingerprint != job.fingerprint or job.task.done()):
                job.stop.set()
                self.state(cid,'stopping')
                if not job.task.done():
                    # Continue scanning peers; finish an in-flight attempt normally.
                    continue
                await asyncio.gather(job.task,return_exceptions=True)
                del self.jobs[cid]
                job = None
            if job is not None and job.stop.is_set():
                self.state(cid,'stopping')
                if not job.task.done():
                    continue
                await asyncio.gather(job.task,return_exceptions=True)
                del self.jobs[cid]
                job = None
            if status != 'eligible':
                self.state(cid,status)
            elif job is None:
                try:
                    worker = self.worker_factory(cid)
                    signal = asyncio.Event()
                    self.state(cid,'starting',reset=True)
                    task = asyncio.create_task(self._run(cid,worker,signal),name=f'dynamic-{self.kind}:{cid}')
                    self.jobs[cid] = RunningJob(signal,task,fingerprint)
                except Exception:
                    self.state(cid,'worker_error')
                    logger.error('Dynamic job startup failed kind=%s channel=%s',self.kind,cid)

    async def shutdown(self):
        jobs = list(self.jobs.values())
        for job in jobs:
            job.stop.set()
        if jobs:
            await asyncio.gather(*(job.task for job in jobs),return_exceptions=True)
        self.jobs.clear()
        for cid in self.ids:
            self.state(cid,'stopped')

    async def run(self, stop):
        try:
            while not stop.is_set():
                if not self.admission_ok():
                    logger.error('Dynamic supervisor lease expired; restart required')
                    stop.set()
                    break
                await self.reconcile()
                if not self.admission_ok():
                    logger.error('Dynamic supervisor lease expired; restart required')
                    stop.set()
                    break
                try:
                    await asyncio.wait_for(stop.wait(),timeout=self.scan_seconds)
                except TimeoutError:
                    pass
        finally:
            await self.shutdown()


def discover(session_factory, ids, *, reminders_only=False):
    from repositories.postgres.channel_repository import ChannelRepository
    from core.platform_channel_check import configuration
    with session_factory() as session:
        repo = ChannelRepository(session)
        rows = repo.list_all(active_only=False)
        by_id = {row.id:row for row in rows}
        result = {}
        for cid in ids:
            row = by_id.get(cid)
            if row is None:
                result[cid] = ('not_found',None)
            elif row.status != 'active':
                result[cid] = ('inactive',None)
            elif row.provider != 'whapi':
                result[cid] = ('invalid_configuration',None)
            else:
                _, checks = configuration(row,rows)
                if any(checks[key] != 'ok' for key in ('token','webhook_secret','independent_credentials')):
                    result[cid] = ('invalid_configuration',None)
                elif reminders_only and row.channel_type != 'dedicated':
                    result[cid] = ('not_applicable', None)
                elif reminders_only and len(repo.get_active_salons(cid)) != 1:
                    result[cid] = ('waiting_salon', None)
                else:
                    result[cid] = ('eligible',(row.provider,row.provider_channel_id,row.credential_ref,row.phone_number,row.channel_type))
        return result


class PeriodicTick:
    """Use the existing scheduler's cadence; never drain reminders/lookups in a tight loop."""
    def __init__(self, worker, *, synchronous=False):
        self.worker = worker
        self.synchronous = synchronous
        self.poll_seconds = worker.poll_seconds

    async def run_once(self):
        if self.synchronous:
            await asyncio.to_thread(self.worker.run_once)
        else:
            await self.worker.run_once()
        return False


def attach_scheduler(primary, name, factory, *, reminders_only=False, session_factory):
    group = DynamicSupervisor(primary.ids,
        lambda: discover(session_factory, primary.ids, reminders_only=reminders_only),
        factory, kind=name, scan_seconds=primary.scan_seconds, lease=primary.lease)
    # One shared limit for all jobs, not one limit per scheduler.
    group.capacity = primary.capacity
    primary.siblings[name] = group
    return group


@asynccontextmanager
async def dynamic_channel_runtime(*, app, stop, engine, session_factory, channel_ids, concurrency, force_text,
                                  health=False, reminders=False, reconciliation=False):
    import httpx
    from sqlalchemy import text
    from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
    from integrations.whatsapp.v2.gateway import WhatsAppGateway
    from integrations.whatsapp.v2.provider_factory import WhatsAppProviderFactory
    from services.postgres.runtime.outbox_worker import OutboxWorker
    from core.runtime_environment import require_runtime_url, require_runtime_database
    # Explicit development/production guard and single supervisor per database.
    require_runtime_url(engine.url)
    # Dedicated session-level advisory lock; never return its physical session
    # to the pool. It coordinates dynamic instances only.
    with engine.connect() as guard:
        try:
            require_runtime_database(guard, engine.url)
            key = 58109071294036714
            if not guard.scalar(text('SELECT pg_try_advisory_lock(:key)'),{'key':key}):
                raise RuntimeError('Dynamic supervisor already running')
            pid = guard.scalar(text('SELECT pg_backend_pid()'))
            lease = SupervisorLease()
            started_at = lease.clock()
            if not owns_lock(guard, key, pid) or not lease.confirm(started_at):
                raise RuntimeError('Dynamic supervisor lock unavailable')
            if reminders:
                guard.execute(text('SELECT 1 FROM salon_reminder_settings LIMIT 1'))
                guard.execute(text('SELECT 1 FROM appointment_reminders LIMIT 1'))
                guard.commit()
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0),follow_redirects=False,trust_env=False,
                    limits=httpx.Limits(max_connections=concurrency,max_keepalive_connections=concurrency)) as client:
                gateway = WhatsAppGateway(WhatsAppProviderFactory(client=client,credential_resolver=EnvironmentCredentialResolver()))
                def factory(cid):
                    return OutboxWorker(session_factory=session_factory,gateway=gateway,channel_id=cid,
                                        retry_http_429=False,force_text=force_text)
                supervisor = DynamicSupervisor(channel_ids,lambda:discover(session_factory,channel_ids),factory,concurrency=concurrency,lease=lease)
                if health:
                    from services.postgres.runtime.health_scheduler import HealthScheduler
                    attach_scheduler(supervisor, 'health', lambda cid: PeriodicTick(
                        HealthScheduler(session_factory=session_factory, channel_id=cid), synchronous=True),
                        session_factory=session_factory)
                if reminders:
                    from services.postgres.runtime.reminder_scheduler import ReminderScheduler
                    attach_scheduler(supervisor, 'reminders', lambda cid: PeriodicTick(
                        ReminderScheduler(session_factory=session_factory, channel_id=cid)),
                        reminders_only=True, session_factory=session_factory)
                if reconciliation:
                    from services.postgres.runtime.reconciliation_scheduler import ReconciliationScheduler
                    attach_scheduler(supervisor, 'reconciliation', lambda cid: PeriodicTick(
                        ReconciliationScheduler(session_factory=session_factory, channel_id=cid), synchronous=True),
                        session_factory=session_factory)
                app.state.dynamic_channel_runtime = supervisor
                entries = [('outbox', supervisor, 'worker_task', 'outbox_enabled')]
                attrs = {'health': ('health_scheduler_task', 'health_scheduler_enabled'),
                         'reminders': ('reminder_task', 'reminders_enabled'),
                         'reconciliation': ('reconciliation_task', 'reconciliation_enabled')}
                entries += [(name, group, *attrs[name]) for name, group in supervisor.siblings.items()]
                tasks = []
                try:
                    tasks.append(asyncio.create_task(lease.watch(stop, lambda: owns_lock(guard, key, pid)),
                                                     name='reservix-supervisor-lock-watchdog'))
                    for name, group, task_attr, flag_attr in entries:
                        task = asyncio.create_task(group.run(stop), name=f'reservix-dynamic-{name}')
                        tasks.append(task)
                        setattr(app.state, task_attr, task)
                        setattr(app.state, flag_attr, True)
                    logger.info('Dynamic supervisor started allowlisted=%s jobs=%s',
                                len(channel_ids), ','.join(name for name, *_ in entries))
                    yield
                finally:
                    stop.set()
                    if tasks:
                        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
                        if any(isinstance(outcome, BaseException) for outcome in outcomes):
                            logger.error('Dynamic supervisor task terminated unexpectedly')
                    for _, _, task_attr, flag_attr in entries:
                        setattr(app.state, task_attr, None)
                        setattr(app.state, flag_attr, False)
                    app.state.dynamic_channel_runtime = None
        finally:
            # Closing the original physical session releases the advisory lock.
            # Never reconnect a lost guard to execute an unlock on a new session.
            guard.invalidate()
