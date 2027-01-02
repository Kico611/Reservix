import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import uuid4

from core.runtime_reliability import (TickProgress, database_engine_options,
    require_current_schema, webhook_worker_ready, supervisor_scans_fresh)
from services.postgres.runtime.dynamic_channel_runtime import DynamicSupervisor
from services.postgres.runtime.dynamic_supervisor_lease import SupervisorLease


class TestProductionReliability(unittest.TestCase):
    def test_development_db_options_unchanged(self):
        self.assertEqual(database_engine_options({}), {'pool_timeout': 30})

    def test_production_db_limits(self):
        settings = database_engine_options({'RESERVIX_ENV': 'production'})
        self.assertEqual(settings['pool_timeout'], 10)
        self.assertEqual(settings['connect_args']['connect_timeout'], 5)
        self.assertIn('statement_timeout=30000', settings['connect_args']['options'])
        self.assertIn('lock_timeout=5000', settings['connect_args']['options'])
        self.assertEqual(settings['connect_args']['tcp_user_timeout'], 15000)

    def test_schema_current_and_mismatch(self):
        conn = Mock()
        for actual, good in [(('head',), True), ((), False), (('old',), False),
                             (('head', 'unexpected'), False)]:
            conn.execute.return_value.scalars.return_value = actual
            if good:
                require_current_schema(conn, ('head',))
            else:
                with self.assertRaises(RuntimeError):
                    require_current_schema(conn, ('head',))
        with self.assertRaises(RuntimeError):
            require_current_schema(conn, ())

    def test_progress_startup_stale_and_recovers(self):
        now = [0.0]
        progress = TickProgress(clock=lambda: now[0])
        now[0] = 179
        self.assertTrue(progress.healthy())
        now[0] = 180
        self.assertFalse(progress.healthy())
        progress.success()
        self.assertTrue(progress.healthy())
        now[0] = 360
        self.assertFalse(progress.healthy())

    def set_up_runtime(self):
        cid = uuid4()
        task = Mock(); task.done.return_value = False
        signal = Mock(); signal.is_set.return_value = False
        runtime = Mock()
        runtime.admission_ok.return_value = True
        runtime.scan_fresh.return_value = True
        runtime.tick_fresh.return_value = True
        runtime.jobs = {cid: SimpleNamespace(task=task, stop=signal)}
        runtime.states = {cid: {'status': 'running'}}
        return cid, SimpleNamespace(outbox_enabled=True, worker_task=task,
                                    dynamic_channel_runtime=runtime)

    def test_webhook_denied_before_runtime_starts(self):
        self.assertFalse(webhook_worker_ready(SimpleNamespace(), uuid4()))

    def test_webhook_channel_only(self):
        cid, state = self.set_up_runtime()
        self.assertTrue(webhook_worker_ready(state, cid))
        self.assertFalse(webhook_worker_ready(state, uuid4()))
        state.outbox_enabled = False
        self.assertFalse(webhook_worker_ready(state, cid))

    def test_webhook_denied_on_failed_lease_or_stale_scan(self):
        cid, state = self.set_up_runtime()
        runtime = state.dynamic_channel_runtime
        runtime.admission_ok.return_value = False
        self.assertFalse(webhook_worker_ready(state, cid))
        runtime.admission_ok.return_value = True
        runtime.scan_fresh.return_value = False
        self.assertFalse(webhook_worker_ready(state, cid))
        runtime.scan_fresh.return_value = True
        runtime.tick_fresh.return_value = False
        self.assertFalse(webhook_worker_ready(state, cid))

    def test_webhook_denied_when_job_stopped_or_failed(self):
        cid, state = self.set_up_runtime()
        job = state.dynamic_channel_runtime.jobs[cid]
        job.stop.is_set.return_value = True
        self.assertFalse(webhook_worker_ready(state, cid))
        job.stop.is_set.return_value = False
        job.task.done.return_value = True
        self.assertFalse(webhook_worker_ready(state, cid))
        job.task.done.return_value = False
        for status in ('worker_error', 'starting', 'stopping', 'inactive'):
            state.dynamic_channel_runtime.states[cid]['status'] = status
            self.assertFalse(webhook_worker_ready(state, cid))

    def test_readiness_checks_all_scans(self):
        cid, state = self.set_up_runtime()
        runtime = state.dynamic_channel_runtime
        group = Mock(); group.scan_fresh.return_value = True
        runtime.siblings = {'health': group}
        self.assertTrue(supervisor_scans_fresh(runtime))
        group.scan_fresh.return_value = False
        self.assertFalse(supervisor_scans_fresh(runtime))


class TestDynamicRuntimeCapacity(unittest.IsolatedAsyncioTestCase):
    async def test_scan_freshness_and_discovery_failure(self):
        now = [0.0]
        sup = DynamicSupervisor(('a',), lambda: {}, Mock(), clock=lambda: now[0])
        self.addAsyncCleanup(sup.shutdown)
        self.assertFalse(sup.scan_fresh())
        await sup.reconcile()
        self.assertTrue(sup.scan_fresh())
        now[0] = 31.0
        self.assertFalse(sup.scan_fresh())
        await sup.reconcile()
        self.assertTrue(sup.scan_fresh())
        def fail():
            raise RuntimeError('simulated')
        sup.load = fail
        await sup.reconcile()
        self.assertFalse(sup.scan_fresh())

    async def test_sixteen_channels_bounded_shared_capacity(self):
        ids = tuple(uuid4() for _ in range(16))
        active, peak, completed = 0, 0, set()
        complete = asyncio.Event()
        lease = SupervisorLease(ttl=10, interval=2)
        desired = {cid: ('eligible', ('x',)) for cid in ids}
        class Worker:
            poll_seconds = .01
            def __init__(self, cid, kind):
                self.cid, self.kind = cid, kind
            async def run_once(self):
                nonlocal active, peak
                active += 1
                peak = max(peak, active)
                try:
                    await asyncio.sleep(.005)
                    completed.add((self.cid, self.kind))
                    if len(completed) == 32:
                        complete.set()
                    return False
                finally:
                    active -= 1
        a = DynamicSupervisor(ids, lambda: desired, lambda cid: Worker(cid, 'outbox'),
                              concurrency=4, lease=lease)
        b = DynamicSupervisor(ids, lambda: desired, lambda cid: Worker(cid, 'health'),
                              concurrency=4, lease=lease)
        b.capacity = a.capacity
        self.addAsyncCleanup(a.shutdown); self.addAsyncCleanup(b.shutdown)
        await a.reconcile(); await b.reconcile()
        await asyncio.wait_for(complete.wait(), 3)
        self.assertLessEqual(peak, 4)
        self.assertEqual(len(completed), 32)
        self.assertTrue(all(a.tick_fresh(cid) and b.tick_fresh(cid) for cid in ids))
        lease.lost = True
        await asyncio.gather(a.shutdown(), b.shutdown())
        self.assertEqual(active, 0)


class TestProductionWebhookIngress(unittest.TestCase):
    """Use the actual router, with DB, parser and provider replaced by doubles."""
    def setUp(self):
        import os
        from unittest.mock import patch
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from api.webhook_v2 import create_webhook_v2_router
        from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator
        self.cid = uuid4()
        self.secret = 'a' * 43
        self.env = {'RESERVIX_ENV': 'production', 'RESERVIX_PRODUCTION_RUNTIME_ENABLED': '1',
                    'RESERVIX_OUTBOX_ENABLED': '1', 'RESERVIX_DYNAMIC_CHANNELS_ENABLED': '1',
                    'RESERVIX_OUTBOX_CHANNEL_IDS': str(self.cid)}
        self.processor = Mock()
        self.processor.get_channel.return_value = SimpleNamespace(status='active', provider='whapi')
        self.processor.process_batch.return_value = SimpleNamespace(processed=1, duplicates=0, ignored=0)
        self.processor.process_status_batch.return_value = SimpleNamespace(processed=1, duplicates=0)
        auth = WebhookAuthenticator(environ={WebhookAuthenticator.variable_name(self.cid): self.secret})
        self.app = FastAPI()
        with patch('api.webhook_v2.WhapiWebhookParser') as parser:
            parser.return_value.parse.return_value = SimpleNamespace(messages=(), ignored_count=0)
            self.app.include_router(create_webhook_v2_router(processor=self.processor, authenticator=auth))
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.context = patch.dict(os.environ, self.env, clear=True)
        self.context.start()
        self.addCleanup(self.context.stop)

    def post(self, kind='messages'):
        return self.client.post(f'/webhook/v2/{self.cid}',
            headers={'X-Reservix-Webhook-Secret': self.secret},
            json={'event': {'type': kind, 'event': 'post'}, 'messages': [], 'statuses': []})

    def test_messages_blocked_when_worker_missing(self):
        response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers['Retry-After'], '3')
        self.processor.process_batch.assert_not_called()
        self.processor.process_status_batch.assert_not_called()

    def test_messages_reach_processor_when_worker_ready(self):
        task = Mock(); task.done.return_value = False
        stop = Mock(); stop.is_set.return_value = False
        runtime = Mock()
        runtime.admission_ok.return_value = True
        runtime.scan_fresh.return_value = True
        runtime.tick_fresh.return_value = True
        runtime.states = {self.cid: {'status': 'running'}}
        runtime.jobs = {self.cid: SimpleNamespace(task=task, stop=stop)}
        self.app.state.outbox_enabled = True
        self.app.state.worker_task = task
        self.app.state.dynamic_channel_runtime = runtime
        self.assertEqual(self.post().status_code, 200)
        self.processor.process_batch.assert_called_once()

    def test_status_callbacks_still_reconcile_when_worker_missing(self):
        from unittest.mock import patch
        with patch('api.webhook_v2.parse_status_receipts', return_value=((), 0)):
            self.assertEqual(self.post('statuses').status_code, 200)
        self.processor.process_status_batch.assert_called_once()
        self.processor.process_batch.assert_not_called()
