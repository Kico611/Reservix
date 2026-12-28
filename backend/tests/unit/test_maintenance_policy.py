import asyncio
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from core.maintenance_policy import cutoffs, MaintenanceCounts, validate_batch


class TestMaintenancePolicy(unittest.TestCase):
    def test_cutoffs(self):
        now = datetime(2027, 1, 1, 12, 0, 30, tzinfo=timezone.utc)
        sessions, buckets = cutoffs(now)
        self.assertEqual(sessions, now - timedelta(days=1))
        self.assertEqual(buckets, int(now.timestamp() // 60) - 1440)

    def test_naive_clock_rejected(self):
        with self.assertRaises(ValueError):
            cutoffs(datetime(2027, 1, 1))

    def test_intervals(self):
        self.assertEqual(MaintenanceCounts(0, 1, 249).interval(250), timedelta(minutes=15))
        for counts in (MaintenanceCounts(250, 0, 0), MaintenanceCounts(0, 250, 0), MaintenanceCounts(0, 0, 250)):
            self.assertEqual(counts.interval(250), timedelta(minutes=1))

    def test_invalid_batch(self):
        for bad in (0, -1, True, 1.5, 1001):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_batch(bad)


class TestMaintenanceLoop(unittest.IsolatedAsyncioTestCase):
    async def test_loop_recovers_after_error_and_stops(self):
        from services.postgres.runtime.maintenance_scheduler import MaintenanceScheduler
        scheduler = MaintenanceScheduler(session_factory=None, poll_seconds=0.01)
        stop = asyncio.Event()
        reached = asyncio.Event()
        loop = asyncio.get_running_loop()
        def successful():
            loop.call_soon_threadsafe(reached.set)
            return MaintenanceCounts(1, 0, 0)
        def tick():
            if scheduler.run_once.call_count == 1:
                raise RuntimeError("simulated DB failure")
            return successful()
        scheduler.run_once = Mock(side_effect=tick)
        task = asyncio.create_task(scheduler.run_forever(stop))
        try:
            await asyncio.wait_for(reached.wait(), timeout=3)
        finally:
            stop.set()
            await asyncio.wait_for(task, timeout=3)
        self.assertGreaterEqual(scheduler.run_once.call_count, 2)
