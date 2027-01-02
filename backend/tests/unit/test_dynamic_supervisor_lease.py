import asyncio
import unittest
from unittest.mock import Mock

from services.postgres.runtime.dynamic_supervisor_lease import SupervisorLease, owns_lock
from services.postgres.runtime.dynamic_channel_runtime import DynamicSupervisor, attach_scheduler


class TestSupervisorLease(unittest.IsolatedAsyncioTestCase):
    def test_expiry_is_sticky(self):
        now = [0.0]
        lease = SupervisorLease(clock=lambda: now[0])
        now[0] = 9.9
        self.assertTrue(lease.valid())
        now[0] = 10.0
        self.assertFalse(lease.valid())
        self.assertFalse(lease.confirm(now[0]))

    def test_confirmation_uses_check_start(self):
        now = [0.0]
        lease = SupervisorLease(clock=lambda: now[0])
        now[0] = 5.0
        self.assertTrue(lease.confirm(2.0))
        now[0] = 12.0
        self.assertFalse(lease.valid())

    def test_lock_query_checks_exact_pid_and_key(self):
        conn = Mock(closed=False, invalidated=False)
        conn.scalar.return_value = True
        key = 58109071294036714
        self.assertTrue(owns_lock(conn, key, 321))
        query, params = conn.scalar.call_args.args
        self.assertIn('objsubid = 1', str(query))
        self.assertIn('pid = pg_backend_pid()', str(query))
        self.assertEqual(params, {'pid': 321, 'high': key >> 32, 'low': key & 0xffffffff})
        conn.commit.assert_called_once()
        conn.scalar.return_value = False
        self.assertFalse(owns_lock(conn, key, 321))

    def test_invalidated_connection_is_not_reconnected(self):
        conn = Mock(closed=False, invalidated=True)
        self.assertFalse(owns_lock(conn, 123, 1))
        conn.scalar.assert_not_called()
        conn.commit.assert_not_called()

    async def test_watchdog_latches_on_failed_check(self):
        for check in (lambda: False, Mock(side_effect=RuntimeError('hidden'))):
            lease = SupervisorLease(interval=.01)
            stop = asyncio.Event()
            await asyncio.wait_for(lease.watch(stop, check), 2)
            self.assertTrue(stop.is_set())
            self.assertFalse(lease.valid())

    async def test_expired_lease_never_starts_job(self):
        now = [0.0]
        lease = SupervisorLease(clock=lambda: now[0])
        factory = Mock()
        sup = DynamicSupervisor(('a',), lambda: {'a': ('eligible', ('x',))}, factory, lease=lease)
        now[0] = 10
        await sup.reconcile()
        factory.assert_not_called()
        self.assertFalse(sup.all_scans_ok())
        self.assertFalse(sup.jobs)

    async def test_expiry_during_discovery_prevents_start(self):
        now = [0.0]
        lease = SupervisorLease(clock=lambda: now[0])
        def load():
            now[0] = 11.0
            return {'a': ('eligible', ('x',))}
        factory = Mock()
        sup = DynamicSupervisor(('a',), load, factory, lease=lease)
        await sup.reconcile()
        factory.assert_not_called()
        self.assertFalse(sup.all_scans_ok())

    async def test_inflight_finishes_no_next_tick(self):
        now = [0.0]
        lease = SupervisorLease(clock=lambda: now[0])
        entered = asyncio.Event()
        finish = asyncio.Event()
        class Worker:
            count = 0
            poll_seconds = .01
            async def run_once(self):
                self.count += 1
                entered.set()
                await finish.wait()
                return True
        worker = Worker()
        sup = DynamicSupervisor(('a',), lambda: {'a': ('eligible', ('x',))}, lambda _: worker, lease=lease)
        self.addAsyncCleanup(sup.shutdown)
        await sup.reconcile()
        await asyncio.wait_for(entered.wait(), 2)
        now[0] = 10.0
        await sup.reconcile()
        self.assertFalse(sup.all_scans_ok())
        self.assertTrue(sup.jobs['a'].stop.is_set())
        self.assertFalse(sup.jobs['a'].task.done())
        finish.set()
        await asyncio.wait_for(sup.jobs['a'].task, 2)
        self.assertEqual(worker.count, 1)

    async def test_schedulers_share_lease(self):
        lease = SupervisorLease()
        sup = DynamicSupervisor(('a',), lambda: {}, Mock(), lease=lease)
        sibling = attach_scheduler(sup, 'health', Mock(), session_factory=None)
        self.assertIs(sibling.lease, lease)
        self.assertIs(sibling.capacity, sup.capacity)
        sup.scan_ok = sibling.scan_ok = True
        self.assertTrue(sup.all_scans_ok())
        lease.lost = True
        self.assertFalse(sup.all_scans_ok())

    async def test_waiting_for_capacity_rechecks_lease(self):
        now = [0.0]
        lease = SupervisorLease(clock=lambda: now[0])
        worker = Mock(poll_seconds=.01)
        sup = DynamicSupervisor(('a',), lambda: {'a': ('eligible', ('x',))}, lambda _: worker,
                                concurrency=1, lease=lease)
        self.addAsyncCleanup(sup.shutdown)
        await sup.capacity.acquire()
        await sup.reconcile()
        await asyncio.sleep(0)
        now[0] = 10.0
        sup.capacity.release()
        await asyncio.wait_for(sup.jobs['a'].task, 2)
        worker.run_once.assert_not_called()
