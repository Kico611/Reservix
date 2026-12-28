import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4


class TestReminderWorkerGuard(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from services.postgres.runtime.outbox_worker import OutboxWorker
        self.gateway = SimpleNamespace(send_text=AsyncMock(), send_menu=AsyncMock())
        self.worker = OutboxWorker(session_factory=None, gateway=self.gateway)
        self.claim = SimpleNamespace(id=1, channel=SimpleNamespace(id=uuid4()),
            recipient=object(), attempts=1,
            payload={'version': 1, 'text': 'Podsjetnik', 'options': [],
                     'allow_numeric_selection': False, 'reminder_appointment_id': str(uuid4())})
        self.worker._claim = Mock(return_value=self.claim)
        self.worker._record = AsyncMock()
        self.worker._reminder_can_dispatch = Mock(return_value=False)
        self.worker._prepare_send = Mock(return_value=True)

    async def test_rejected_reminder_never_reaches_gateway(self):
        self.assertTrue(await self.worker.run_once())
        self.gateway.send_text.assert_not_awaited()
        self.gateway.send_menu.assert_not_awaited()
        self.worker._record.assert_awaited_once_with(self.claim, 'mark_failed', 'reminder_not_eligible')
        self.worker._prepare_send.assert_not_called()

    async def test_eligible_reminder_reaches_gateway(self):
        self.worker._reminder_can_dispatch.return_value = True
        await self.worker._send(self.claim)
        self.worker._prepare_send.assert_called_once_with(self.claim)
        self.gateway.send_text.assert_awaited_once_with(channel=self.claim.channel,
            recipient=self.claim.recipient, text='Podsjetnik')

    async def test_normal_message_does_not_use_reminder_guard(self):
        del self.claim.payload['reminder_appointment_id']
        await self.worker._send(self.claim)
        self.worker._reminder_can_dispatch.assert_not_called()
        self.worker._prepare_send.assert_called_once_with(self.claim)
        self.gateway.send_text.assert_awaited_once()

    async def test_pre_send_guard_rejects_normal_message(self):
        del self.claim.payload['reminder_appointment_id']
        self.worker._prepare_send.return_value = False
        self.assertTrue(await self.worker.run_once())
        self.worker._prepare_send.assert_called_once_with(self.claim)
        self.gateway.send_text.assert_not_awaited()
        self.gateway.send_menu.assert_not_awaited()
        self.worker._record.assert_not_awaited()

    async def test_pre_send_guard_rejects_eligible_reminder(self):
        self.worker._reminder_can_dispatch.return_value = True
        self.worker._prepare_send.return_value = False
        self.assertTrue(await self.worker.run_once())
        self.worker._reminder_can_dispatch.assert_called_once_with(self.claim)
        self.worker._prepare_send.assert_called_once_with(self.claim)
        self.gateway.send_text.assert_not_awaited()
        self.gateway.send_menu.assert_not_awaited()
        self.worker._record.assert_not_awaited()

    async def test_guard_exception_never_reaches_gateway(self):
        self.worker._reminder_can_dispatch.side_effect = RuntimeError('test db unavailable')
        self.assertTrue(await self.worker.run_once())
        self.gateway.send_text.assert_not_awaited()
        self.gateway.send_menu.assert_not_awaited()
        self.worker._record.assert_awaited_once_with(self.claim, 'mark_unknown', 'unexpected_send_error')
