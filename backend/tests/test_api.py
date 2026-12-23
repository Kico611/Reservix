import unittest
from unittest.mock import MagicMock, AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.webhook import create_webhook_router
from api.reservations import create_reservations_router


class TestWebhookRouter(unittest.TestCase):

    def setUp(self):

        self.engine = MagicMock()
        self.engine.process_message = AsyncMock()

        app = FastAPI()

        app.include_router(
            create_webhook_router(
                self.engine,
                "38761111111"
            )
        )

        self.client = TestClient(app)

    def test_receive_whapi_message(self):

        response = self.client.post(
            "/webhook/",
            json={
                "messages": [
                    {
                        "from": "38762222222",
                        "text": {"body": "termin"}
                    }
                ]
            }
        )

        self.assertEqual(response.status_code, 200)

        self.engine.process_message.assert_awaited_once_with(
            "38762222222",
            "termin"
        )

    def test_flat_message_format(self):

        response = self.client.post(
            "/webhook/",
            json={
                "From": "38762222222",
                "Body": "termin"
            }
        )

        self.assertEqual(response.status_code, 200)

        self.engine.process_message.assert_awaited_once_with(
            "38762222222",
            "termin"
        )

    def test_ignore_own_message(self):

        response = self.client.post(
            "/webhook/",
            json={
                "messages": [
                    {
                        "from": "38761111111",
                        "text": {"body": "termin"}
                    }
                ]
            }
        )

        self.assertEqual(response.status_code, 200)

        self.engine.process_message.assert_not_awaited()

    def test_missing_sender(self):

        response = self.client.post(
            "/webhook/",
            json={}
        )

        self.assertEqual(response.status_code, 200)

        self.engine.process_message.assert_not_awaited()


class TestReservationsRouter(unittest.TestCase):

    def setUp(self):

        self.cancel = AsyncMock()

        app = FastAPI()

        app.include_router(
            create_reservations_router(self.cancel)
        )

        self.client = TestClient(app)

        self.payload = {
            "salonId": "salon_1",
            "rezervirao": "38762222222",
            "od": "09:00",
            "do": "09:30",
            "datum": "2027-01-10"
        }

    def test_successful_cancellation(self):

        self.cancel.return_value = True

        response = self.client.post(
            "/cancel_reservation/",
            json=self.payload
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json(),
            {"success": True}
        )

        self.cancel.assert_awaited_once_with(
            "salon_1",
            "38762222222",
            "09:00",
            "09:30",
            "2027-01-10"
        )

    def test_failed_cancellation(self):

        self.cancel.return_value = False

        response = self.client.post(
            "/cancel_reservation/",
            json=self.payload
        )

        self.assertFalse(
            response.json()["success"]
        )

    def test_missing_cancellation_data(self):

        response = self.client.post(
            "/cancel_reservation/",
            json={}
        )

        self.assertEqual(
            response.json(),
            {
                "success": False,
                "error": "Nedostaju podaci"
            }
        )

        self.cancel.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()