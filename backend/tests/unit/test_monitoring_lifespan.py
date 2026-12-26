import os
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
import main


class TestMonitoringLifespan(unittest.TestCase):
    def test_monitor_start_and_graceful_shutdown(self):
        async def wait(stop):
            await stop.wait()
        flags = {'RESERVIX_MONITORING_ENABLED':'1', 'RESERVIX_OUTBOX_ENABLED':'0',
            'RESERVIX_HEALTH_SCHEDULER_ENABLED':'0', 'RESERVIX_REMINDERS_ENABLED':'0',
            'RESERVIX_RECONCILIATION_ENABLED':'0', 'RESERVIX_MAINTENANCE_ENABLED':'0'}
        with patch.dict(os.environ, flags), patch('main._check_database'), \
                patch.object(main.engine, 'dispose'), patch('main.MonitoringScheduler') as cls:
            cls.return_value.run_forever = AsyncMock(side_effect=wait)
            app = main.create_app()
            with TestClient(app) as client:
                self.assertTrue(app.state.monitoring_enabled)
                self.assertEqual(client.get('/health/ready').status_code, 200)
            self.assertFalse(app.state.monitoring_enabled)
            self.assertTrue(app.state.monitoring_task.done())
            cls.return_value.validate_startup.assert_called_once()
            cls.return_value.run_forever.assert_awaited_once()
