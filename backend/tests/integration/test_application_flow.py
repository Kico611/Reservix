import os
import runpy
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from conversations.states import ConversationState
from fastapi.routing import iter_route_contexts


class TestApplicationFlow(unittest.TestCase):
    def test_startup_booking_and_cancellation(self):
        sender = "38760000000"
        own_number = "38761111111"
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        db = MagicMock()
        scheduler = MagicMock()
        send_text = AsyncMock(return_value=True)
        main_path = Path(__file__).resolve().parents[1] / "main.py"

        # Never initialize a real Firebase app or send WhatsApp messages.
        with (
            patch.dict(os.environ, {"MY_WHATSAPP_NUMBER": own_number}),
            patch("core.firebase.get_firestore_client", return_value=db),
            patch("firebase_admin.initialize_app", side_effect=AssertionError("Use core.firebase")),
            patch("firebase_admin.firestore.client", side_effect=AssertionError("Unexpected Firestore client")),
            patch("integrations.whatsapp.whapi_client.posalji_tekst_poruku", send_text),
            patch("tasks.scheduler.create_scheduler", return_value=scheduler),
        ):
            main = runpy.run_path(str(main_path))
            app = main["app"]
            salon = main["salon_repository"]
            schedule = main["schedule_repository"]
            booking = main["booking_repository"]
            sessions = main["session_store"]

            for path in ("/webhook/", "/cancel_reservation/"):
                self.assertEqual(
                        sum(
                            route.path == path
                            and "POST" in (route.methods or set())
                            for route in iter_route_contexts(app.routes)
                        ),
                        1,
                        f"Expected exactly one POST route: {path}"
                    )
            services = [
                {"id": "service_1", "naziv": "Šišanje", "cijena": 15, "trajanje": 30},
                {"id": "service_2", "naziv": "Brada", "cijena": 10, "trajanje": 15},
            ]
            reservation = {
                "datum": tomorrow, "od": "09:00", "do": "09:30",
                "rezervirao": sender, "usluga_id": "service_1", "termin_broj": "test_1",
            }
            with (
                patch.object(salon, "get_all_salons", return_value=[{"id": "salon_1", "naziv": "Test salon"}]),
                patch.object(salon, "get_salon", return_value={"id": "salon_1", "naziv": "Test salon"}),
                patch.object(salon, "get_salon_services", return_value=services),
                patch.object(schedule, "get_schedule", return_value=[{
                    "datum": tomorrow, "pocetak_rada": "09:00", "kraj_rada": "11:00",
                    "zauzeti_termini": [], "pauze": [],
                }]),
                patch.object(booking, "book_appointment", return_value=True) as create,
                patch.object(booking, "get_user_reservations", return_value=[reservation]),
                patch.object(booking, "cancel_reservation_by_number", return_value=True) as cancel,
                patch.object(booking, "cancel_reservation_from_admin", return_value=reservation) as admin_cancel,
            ):
                with TestClient(app) as client:
                    scheduler.start.assert_called_once()

                    def message(text, expected_state, expected_text):
                        before = send_text.await_count
                        response = client.post("/webhook/", json={"messages": [
                            {"from": sender, "text": {"body": text}}
                        ]})
                        self.assertEqual(response.status_code, 200)
                        self.assertEqual(sessions.get_state(sender), expected_state)
                        self.assertGreater(send_text.await_count, before)
                        self.assertIn(expected_text, send_text.await_args.args[1])

                    message("termin", ConversationState.SELECT_SALON, "Test salon")
                    message("1", ConversationState.SELECT_SERVICE, "Šišanje")
                    message("1", ConversationState.SELECT_APPOINTMENT, "09:00")
                    message("1", ConversationState.IDLE, "Rezervacija uspješna")
                    create.assert_called_once_with("salon_1", tomorrow, "09:00", "09:30", sender, "service_1")
                    message("otkazi", ConversationState.SELECT_CANCELLATION, "09:00")
                    message("1", ConversationState.IDLE, "Uspješno otkazano")
                    cancel.assert_called_once_with("salon_1", "test_1")

                    before = send_text.await_count
                    response = client.post("/cancel_reservation/", json={
                        "salonId": "salon_1", "rezervirao": sender,
                        "od": "09:00", "do": "09:30", "datum": tomorrow,
                    })
                    self.assertEqual(response.status_code, 200)
                    self.assertTrue(response.json()["success"])
                    admin_cancel.assert_called_once_with("salon_1", sender, "09:00", "09:30", tomorrow)
                    self.assertEqual(send_text.await_count, before + 1)
                    self.assertIn("otkazan", send_text.await_args.args[1])
                scheduler.shutdown.assert_called_once()


if __name__ == "__main__":
    unittest.main()
