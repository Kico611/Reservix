import asyncio
import unittest
from services.postgres.runtime.dynamic_channel_runtime import DynamicSupervisor

class Worker:
    poll_seconds = 0.01
    def __init__(self, gate=None):
        self.count = 0
        self.gate = gate
    async def run_once(self):
        self.count += 1
        if self.gate:
            await self.gate.wait()
        return False

class TestDynamicSupervisor(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.rows = {'a':('eligible',('x',)), 'b':('inactive',None)}
        self.workers = {}
        def factory(cid):
            w = Worker(); self.workers.setdefault(cid,[]).append(w); return w
        self.sup = DynamicSupervisor(('a','b'),lambda:self.rows.copy(),factory)
        self.addAsyncCleanup(self.sup.shutdown)
    async def tick(self):
        await self.sup.reconcile()
        await asyncio.sleep(0.03)
    async def test_start_only_eligible_and_snapshot(self):
        await self.tick()
        self.assertEqual(set(self.workers),{'a'})
        self.assertEqual(self.sup.snapshot()['a']['status'],'running')
        self.assertIsNotNone(self.sup.snapshot()['a']['last_tick_at'])
        self.assertEqual(self.sup.snapshot()['b']['status'],'inactive')
        await self.tick()
        self.assertEqual(len(self.workers['a']),1)
    async def test_start_stop_reactivate_and_isolation(self):
        await self.tick()
        self.rows['b']=('eligible',('y',))
        await self.tick()
        original = self.workers['b'][0]
        self.rows['a']=('inactive',None)
        await self.tick(); await self.tick()
        self.assertNotIn('a',self.sup.jobs)
        self.assertIs(self.workers['b'][0],original)
        self.rows['a']=('eligible',('x',))
        await self.tick()
        self.assertEqual(len(self.workers['a']),2)
    async def test_discovery_failure_stops_claiming(self):
        await self.tick()
        def fail(): raise RuntimeError('hidden')
        self.sup.load = fail
        await self.tick(); await self.tick()
        self.assertFalse(self.sup.jobs)
        self.assertEqual(self.sup.snapshot()['a']['status'],'discovery_error')
    async def test_inflight_drain_does_not_block_peer(self):
        gate=asyncio.Event()
        self.sup.worker_factory=lambda cid:Worker(gate if cid=='a' else None)
        await self.tick()
        task=self.sup.jobs['a'].task
        self.rows['a']=('inactive',None);self.rows['b']=('eligible',('y',))
        await self.tick()
        self.assertFalse(task.done());self.assertTrue(self.sup.jobs['a'].stop.is_set())
        self.assertEqual(self.sup.snapshot()['b']['status'],'running')
        gate.set();await self.tick();await self.tick()
        self.assertNotIn('a',self.sup.jobs)
    async def test_invalid_configuration_never_starts(self):
        self.rows['a']=('invalid_configuration',None)
        await self.tick()
        self.assertFalse(self.workers)
