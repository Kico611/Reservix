import asyncio
import unittest
from unittest.mock import patch
from services.postgres.runtime.dynamic_channel_runtime import DynamicSupervisor, PeriodicTick, attach_scheduler

class Worker:
    poll_seconds=.01
    def __init__(self): self.count=0
    async def run_once(self): self.count+=1; return True

class SyncWorker:
    poll_seconds=.01
    def run_once(self): return True

class TestDynamicSchedulers(unittest.IsolatedAsyncioTestCase):
    async def test_periodic_ticks_never_drain(self):
        self.assertFalse(await PeriodicTick(SyncWorker(),synchronous=True).run_once())
        self.assertFalse(await PeriodicTick(Worker()).run_once())

    async def test_shared_capacity_and_snapshot(self):
        desired={'a':('eligible',('x',)),'b':('inactive',None)}
        primary=DynamicSupervisor(('a','b'),lambda:desired.copy(),lambda cid:Worker())
        self.addAsyncCleanup(primary.shutdown)
        with patch('services.postgres.runtime.dynamic_channel_runtime.discover',return_value=desired):
            group=attach_scheduler(primary,'health',lambda cid:PeriodicTick(Worker()),session_factory=None)
            self.addAsyncCleanup(group.shutdown)
            self.assertIs(group.capacity,primary.capacity)
            self.assertFalse(primary.all_scans_ok())
            await primary.reconcile();await group.reconcile();await asyncio.sleep(.03)
            self.assertTrue(primary.all_scans_ok())
            snap=primary.snapshot()
            self.assertEqual(snap['a']['schedulers']['health']['status'],'running')
            self.assertEqual(snap['b']['schedulers']['health']['status'],'inactive')
            self.assertIsNotNone(snap['a']['schedulers']['health']['last_tick_at'])
            group.scan_ok=False
            self.assertFalse(primary.all_scans_ok())

    async def test_scheduler_stops_and_restarts_independently(self):
        desired={'a':('eligible',('x',)),'b':('not_applicable',None)}
        primary=DynamicSupervisor(('a','b'),lambda:desired.copy(),lambda cid:Worker())
        workers=[]
        def factory(cid):
            w=Worker();workers.append(w);return PeriodicTick(w)
        with patch('services.postgres.runtime.dynamic_channel_runtime.discover',side_effect=lambda *a,**kw:desired.copy()) as mock:
            group=attach_scheduler(primary,'reminders',factory,reminders_only=True,session_factory=None)
            self.addAsyncCleanup(group.shutdown)
            await group.reconcile();await asyncio.sleep(.03)
            self.assertEqual(set(group.jobs),{'a'})
            self.assertTrue(mock.call_args.kwargs['reminders_only'])
            desired['a']=('inactive',None)
            await group.reconcile();await asyncio.sleep(.03);await group.reconcile()
            self.assertFalse(group.jobs)
            self.assertEqual(primary.snapshot()['a']['schedulers']['reminders']['status'],'inactive')
            desired['a']=('eligible',('x',))
            await group.reconcile();await asyncio.sleep(.03)
            self.assertEqual(len(workers),2)
            self.assertEqual(group.states['a']['status'],'running')
