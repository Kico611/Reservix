import asyncio
import unittest
from uuid import uuid4
from services.postgres.runtime.multi_channel_runtime import (
    parse_channel_ids, parse_concurrency, ChannelJob, run_group,
)


class TestMultiChannelConfig(unittest.TestCase):
    def test_explicit_allowlist(self):
        a, b = uuid4(), uuid4()
        self.assertEqual(parse_channel_ids(f'{a}, {b}'), (a, b))
        self.assertEqual(parse_channel_ids(None), ())
        self.assertEqual(parse_channel_ids(''), ())

    def test_invalid_allowlist(self):
        a = uuid4()
        for value in ('all', f'{a},', f'{a},{a}', ','.join(str(uuid4()) for _ in range(101))):
            with self.subTest(value=value[:20]), self.assertRaises(ValueError):
                parse_channel_ids(value)

    def test_concurrency_bounds(self):
        self.assertEqual(parse_concurrency('4'), 4)
        for value in ('0', '9', 'x', '1.5'):
            with self.assertRaises(ValueError):
                parse_concurrency(value)


class TestMultiChannelJobs(unittest.IsolatedAsyncioTestCase):
    async def test_capacity_and_every_channel_runs(self):
        stop = asyncio.Event()
        seen = set()
        ids = [uuid4() for _ in range(6)]
        running = peak = 0

        def job(cid):
            async def tick():
                nonlocal running, peak
                running += 1
                peak = max(peak, running)
                await asyncio.sleep(.01)
                running -= 1
                seen.add(cid)
                if len(seen) == len(ids):
                    stop.set()
            return ChannelJob(cid, 'outbox', tick, 1)
        await asyncio.wait_for(run_group([job(cid) for cid in ids], stop, asyncio.Semaphore(2)), 2)
        self.assertEqual(seen, set(ids))
        self.assertEqual(peak, 2)
        self.assertEqual(running, 0)

    async def test_failure_does_not_stop_peer(self):
        stop = asyncio.Event()
        failed = asyncio.Event()
        async def broken():
            failed.set()
            raise RuntimeError('simulated')
        async def healthy():
            await failed.wait()
            stop.set()
        jobs = [ChannelJob(uuid4(), 'health', broken, .01),
                ChannelJob(uuid4(), 'outbox', healthy, .01)]
        with self.assertLogs('services.postgres.runtime.multi_channel_runtime', 'ERROR'):
            await asyncio.wait_for(run_group(jobs, stop, asyncio.Semaphore(2)), 2)
        self.assertTrue(stop.is_set())

    async def test_stop_waits_for_inflight_and_skips_waiting_job(self):
        stop, started, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        seen = []
        async def first():
            started.set()
            await release.wait()
            seen.append('finished')
        async def second():
            seen.append('unexpected')
        jobs = [ChannelJob(uuid4(), 'outbox', first, 1), ChannelJob(uuid4(), 'outbox', second, 1)]
        task = asyncio.create_task(run_group(jobs, stop, asyncio.Semaphore(1)))
        await asyncio.wait_for(started.wait(), 1)
        stop.set()
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        release.set()
        await asyncio.wait_for(task, 1)
        self.assertEqual(seen, ['finished'])

    async def test_sync_jobs_run_outside_event_loop(self):
        import threading
        stop = asyncio.Event()
        main_thread = threading.get_ident()
        seen = []
        def tick():
            seen.append(threading.get_ident())
        async def finish():
            while not seen:
                await asyncio.sleep(.001)
            stop.set()
        jobs = [ChannelJob(uuid4(), 'health', tick, 1, synchronous=True),
                ChannelJob(uuid4(), 'outbox', finish, 1)]
        await asyncio.wait_for(run_group(jobs, stop, asyncio.Semaphore(2)), 2)
        self.assertNotEqual(seen[0], main_thread)
