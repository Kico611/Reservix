"""Opt-in local, allowlisted Outbox supervisor. No status changes or provider probes.
Only one application process may use this mode. Existing static mode is unchanged.
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from dataclasses import dataclass

logger = logging.getLogger(__name__)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


@dataclass
class RunningJob:
    stop: asyncio.Event
    task: asyncio.Task
    fingerprint: tuple


class DynamicSupervisor:
    def __init__(self, ids, load, worker_factory, *, concurrency=4, scan_seconds=3):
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
        return {str(cid):dict(state) for cid,state in self.states.items()}

    def state(self, cid, status, *, reset=False):
        last = None if reset else self.states[cid]['last_tick_at']
        self.states[cid] = {'status':status,'last_tick_at':last}

    async def _run(self, cid, worker, stop):
        while not stop.is_set():
            worked = False
            try:
                async with self.capacity:
                    if stop.is_set():
                        break
                    worked = await worker.run_once()
                if not stop.is_set():
                    self.states[cid] = {'status':'running','last_tick_at':timestamp()}
            except Exception:
                if not stop.is_set():
                    self.state(cid,'worker_error')
                logger.error('Dynamic Outbox tick failed channel=%s',cid)
            if worked:
                await asyncio.sleep(0)
            elif not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(),timeout=worker.poll_seconds)
                except TimeoutError:
                    pass

    async def reconcile(self):
        try:
            desired = await asyncio.to_thread(self.load)
            self.scan_ok = True
        except Exception:
            # Do not continue claiming indefinitely after a failed discovery.
            self.scan_ok = False
            desired = {cid:('discovery_error',None) for cid in self.ids}
            logger.error('Dynamic channel discovery failed')
        for cid in self.ids:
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
                    task = asyncio.create_task(self._run(cid,worker,signal),name=f'dynamic-outbox:{cid}')
                    self.jobs[cid] = RunningJob(signal,task,fingerprint)
                except Exception:
                    self.state(cid,'worker_error')
                    logger.error('Dynamic Outbox startup failed channel=%s',cid)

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
                await self.reconcile()
                try:
                    await asyncio.wait_for(stop.wait(),timeout=self.scan_seconds)
                except TimeoutError:
                    pass
        finally:
            await self.shutdown()


def discover(session_factory, ids):
    from repositories.postgres.channel_repository import ChannelRepository
    from core.platform_channel_check import configuration
    with session_factory() as session:
        rows = ChannelRepository(session).list_all(active_only=False)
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
                else:
                    result[cid] = ('eligible',(row.provider,row.provider_channel_id,row.credential_ref,row.phone_number,row.channel_type))
        return result


@asynccontextmanager
async def dynamic_channel_runtime(*, app, stop, engine, session_factory, channel_ids, concurrency, force_text):
    import httpx
    from sqlalchemy import text
    from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
    from integrations.whatsapp.v2.gateway import WhatsAppGateway
    from integrations.whatsapp.v2.provider_factory import WhatsAppProviderFactory
    from services.postgres.runtime.outbox_worker import OutboxWorker
    # Keep the local development guard and a single supervisor per database.
    if engine.url.get_backend_name() != 'postgresql' or engine.url.host not in {'localhost','127.0.0.1','::1'}:
        raise RuntimeError('Dynamic mode requires local PostgreSQL')
    # Dedicated session-level advisory lock; release explicitly before pooling.
    # It coordinates dynamic instances only; do not run static workers concurrently.
    with engine.connect() as guard:
        if guard.scalar(text('SELECT current_database()')) != 'reservix_dev':
            raise RuntimeError('Dynamic mode requires reservix_dev')
        key = 58109071294036714
        if not guard.scalar(text('SELECT pg_try_advisory_lock(:key)'),{'key':key}):
            raise RuntimeError('Dynamic supervisor already running')
        guard.commit()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0),follow_redirects=False,trust_env=False,
                    limits=httpx.Limits(max_connections=concurrency,max_keepalive_connections=concurrency)) as client:
                gateway = WhatsAppGateway(WhatsAppProviderFactory(client=client,credential_resolver=EnvironmentCredentialResolver()))
                def factory(cid):
                    return OutboxWorker(session_factory=session_factory,gateway=gateway,channel_id=cid,
                                        retry_http_429=False,force_text=force_text)
                supervisor = DynamicSupervisor(channel_ids,lambda:discover(session_factory,channel_ids),factory,concurrency=concurrency)
                app.state.dynamic_channel_runtime = supervisor
                app.state.outbox_enabled = True
                task = asyncio.create_task(supervisor.run(stop),name='reservix-dynamic-outbox')
                app.state.worker_task = task
                logger.info('Dynamic Outbox supervisor started allowlisted=%s',len(channel_ids))
                try:
                    yield
                finally:
                    stop.set()
                    await asyncio.gather(task,return_exceptions=True)
                    app.state.dynamic_channel_runtime = None
                    app.state.outbox_enabled = False
        finally:
            try:
                guard.execute(text('SELECT pg_advisory_unlock(:key)'),{'key':key})
                guard.commit()
            except Exception:
                guard.invalidate()
