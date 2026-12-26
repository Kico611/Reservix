import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

import main


class TestReservixApplication(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"RESERVIX_OUTBOX_ENABLED": "0", "RESERVIX_REMINDERS_ENABLED": "0",
                                      "RESERVIX_RECONCILIATION_ENABLED": "0",
                                      "RESERVIX_HEALTH_SCHEDULER_ENABLED": "0"})
        env.start()
        self.addCleanup(env.stop)
        database = patch("main._check_database")
        self.check_database = database.start()
        self.addCleanup(database.stop)
        dispose = patch.object(main.engine, "dispose")
        self.dispose = dispose.start()
        self.addCleanup(dispose.stop)
        self.app = main.create_app()

    def test_health_and_cleanup(self):
        with TestClient(self.app) as client:
            self.assertEqual(client.get("/health/live").json(), {"status": "ok"})
            self.assertEqual(client.get("/health/ready").json(), {
                "status": "ok", "outbox_enabled": False,
                "health_scheduler_enabled": False,
            })
            self.assertIsNone(self.app.state.worker_task)
            self.assertIsNone(self.app.state.reminder_task)
            self.assertFalse(self.app.state.reminders_enabled)
            self.assertIsNone(self.app.state.reconciliation_task)
            self.assertFalse(self.app.state.reconciliation_enabled)
            self.assertIsNone(self.app.state.health_scheduler_task)
            self.assertFalse(self.app.state.health_scheduler_enabled)
        self.dispose.assert_called_once()

    def test_reminders_require_outbox(self):
        with patch.dict(os.environ, {"RESERVIX_REMINDERS_ENABLED": "1"}):
            with self.assertRaisesRegex(RuntimeError, "Reminders require"):
                with TestClient(self.app):
                    pass
        self.dispose.assert_called_once()

    def test_reconciliation_requires_outbox(self):
        with patch.dict(os.environ, {"RESERVIX_RECONCILIATION_ENABLED": "1"}):
            with self.assertRaisesRegex(RuntimeError, "Reconciliation requires"):
                with TestClient(self.app):
                    pass
        self.dispose.assert_called_once()

    def test_only_new_webhook_is_registered(self):

        with TestClient(self.app) as client:

            response = client.post(
                f"/webhook/v2/{uuid4()}",
                json={}
            )

            self.assertEqual(
                response.status_code,
                401
            )

            response = client.post(
                "/webhook/",
                json={}
            )

            self.assertEqual(
                response.status_code,
                404
            )

            response = client.post(
                "/cancel_reservation/",
                json={}
            )

            self.assertEqual(
                response.status_code,
                404
            )

    def test_unauthorized_webhook(self):
        with TestClient(self.app) as client:
            result = client.post(f"/webhook/v2/{uuid4()}", json={})
            self.assertEqual(result.status_code, 401)

    def test_readiness_database_failure(self):
        with TestClient(self.app) as client:
            self.check_database.side_effect = RuntimeError("test database failure")
            self.assertEqual(client.get("/health/ready").status_code, 503)
            self.assertEqual(client.get("/health/live").status_code, 200)

    def test_startup_database_failure_disposes_pool(self):
        self.check_database.side_effect = RuntimeError("test database failure")
        with self.assertRaises(RuntimeError):
            with TestClient(self.app):
                pass
        self.dispose.assert_called_once()


if __name__ == "__main__":
    unittest.main()
