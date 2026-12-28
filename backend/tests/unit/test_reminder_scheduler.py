import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, Mock, patch
from uuid import uuid4

from services.postgres.runtime.reminder_scheduler import ReminderScheduler, try_channel_lock


class TestReminderScheduler(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.factory = MagicMock()
        self.session = self.factory.begin.return_value.__enter__.return_value
        self.channel = uuid4()
        self.scheduler = ReminderScheduler(session_factory=self.factory,
                                           channel_id=self.channel, poll_seconds=.01)
        self.scheduler._enqueue = Mock(return_value=[1, 2])

    async def test_tick_commits_and_counts(self):
        self.session.scalar.return_value = True
        self.assertEqual(await self.scheduler.run_once(), 2)
        self.scheduler._enqueue.assert_called_once_with(self.session)
        self.factory.begin.return_value.__exit__.assert_called_once_with(None, None, None)
        self.assertEqual(self.session.scalar.call_args.args[1],
                         {'key': f'reservix:reminder-scheduler:{self.channel}'})

    async def test_lock_busy_does_not_enqueue(self):
        self.session.scalar.return_value = False
        self.assertEqual(await self.scheduler.run_once(), 0)
        self.scheduler._enqueue.assert_not_called()

    async def test_error_leaves_transaction_with_exception(self):
        self.session.scalar.return_value = True
        self.scheduler._enqueue.side_effect = RuntimeError('db error')
        with self.assertRaises(RuntimeError):
            await self.scheduler.run_once()
        self.assertIs(self.factory.begin.return_value.__exit__.call_args.args[0], RuntimeError)

    async def test_commit_error_is_not_reported_as_success(self):
        self.session.scalar.return_value = True
        self.factory.begin.return_value.__exit__.side_effect = RuntimeError('commit failed')
        with self.assertRaises(RuntimeError):
            await self.scheduler.run_once()

    async def test_stop_before_start(self):
        stop = asyncio.Event()
        stop.set()
        self.scheduler.run_once = AsyncMock()
        await self.scheduler.run_forever(stop)
        self.scheduler.run_once.assert_not_awaited()

    async def test_failure_then_recovery(self):
        stop = asyncio.Event()
        attempts = 0
        async def tick():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise RuntimeError('temporary error')
            stop.set()
            return 1
        self.scheduler.run_once = AsyncMock(side_effect=tick)
        with self.assertLogs('services.postgres.runtime.reminder_scheduler', level='INFO'):
            await asyncio.wait_for(self.scheduler.run_forever(stop), timeout=2)
        self.assertEqual(attempts, 2)

    async def test_stop_waits_for_running_tick(self):
        stop, entered, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        async def tick():
            entered.set()
            await release.wait()
            return 0
        self.scheduler.run_once = AsyncMock(side_effect=tick)
        task = asyncio.create_task(self.scheduler.run_forever(stop))
        try:
            await asyncio.wait_for(entered.wait(), timeout=2)
            stop.set()
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            release.set()
            await asyncio.wait_for(task, timeout=2)
            self.scheduler.run_once.assert_awaited_once()
        finally:
            release.set()
            if not task.done():
                await task

    async def test_same_instance_serializes_ticks(self):
        import threading
        entered, release = threading.Event(), threading.Event()
        calls = []
        def tick():
            calls.append(1)
            entered.set()
            release.wait(2)
            return 0
        self.scheduler._tick = tick
        first = asyncio.create_task(self.scheduler.run_once())
        second = asyncio.create_task(self.scheduler.run_once())
        try:
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            await asyncio.sleep(.02)
            self.assertEqual(len(calls), 1)
        finally:
            release.set()
            await asyncio.gather(first, second)
        self.assertEqual(len(calls), 2)

    def test_invalid_configuration(self):
        for changes in ({'channel_id': None}, {'poll_seconds': 0},
                        {'poll_seconds': float('nan')}, {'batch_size': 501}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ReminderScheduler(**(dict(session_factory=self.factory,
                    channel_id=self.channel) | changes))
