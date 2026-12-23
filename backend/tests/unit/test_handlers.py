import unittest
from unittest.mock import MagicMock, AsyncMock

from conversations.handlers import ConversationHandlers
from conversations.session_store import SessionStore
from conversations.states import ConversationState


class TestConversationHandlers(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.session_store = SessionStore()
        self.salon_repository = MagicMock()
        self.availability_service = MagicMock()
        self.booking_service = MagicMock()
        self.send_text = AsyncMock()

        self.sender = "38760000000"
        self.session = self.session_store.touch(self.sender)

        self.handlers = ConversationHandlers(
            session_store=self.session_store,
            salon_repository=self.salon_repository,
            availability_service=self.availability_service,
            booking_service=self.booking_service,
            send_text=self.send_text
        )

    async def test_show_salons(self):

        self.salon_repository.get_all_salons.return_value = [
            {"id": "salon_1", "naziv": "Beauty Studio"}
        ]

        await self.handlers.show_salons(self.sender)

        self.assertEqual(
            self.session_store.get_state(self.sender),
            ConversationState.SELECT_SALON
        )

        self.assertEqual(
            self.session["salon_map"],
            {1: "salon_1"}
        )

        self.send_text.assert_awaited_once()

    async def test_show_multiple_services(self):

        self.salon_repository.get_salon_services.return_value = [
            {"id": "service_1", "naziv": "Šišanje", "cijena": 15},
            {"id": "service_2", "naziv": "Brada", "cijena": 10}
        ]

        await self.handlers.show_services(
            self.sender, "salon_1"
        )

        self.assertEqual(
            self.session_store.get_state(self.sender),
            ConversationState.SELECT_SERVICE
        )

        self.assertEqual(
            self.session["service_map"],
            {1: "service_1", 2: "service_2"}
        )

    async def test_single_service_skips_selection(self):

        self.salon_repository.get_salon_services.return_value = [
            {"id": "service_1", "naziv": "Šišanje", "cijena": 15}
        ]

        self.handlers.show_appointments = AsyncMock()

        await self.handlers.show_services(
            self.sender, "salon_1"
        )

        self.assertEqual(
            self.session["service_id"], "service_1"
        )

        self.handlers.show_appointments.assert_awaited_once_with(
            self.sender, "salon_1"
        )

    async def test_show_appointments(self):

        self.session["service_id"] = "service_1"

        self.availability_service.get_appointments.return_value = [
            {
                "datum": "2027-01-10",
                "termini": [
                    {"vrijeme": "09:00", "do": "09:30"}
                ]
            }
        ]

        self.salon_repository.get_salon.return_value = {
            "naziv": "Beauty Studio"
        }

        await self.handlers.show_appointments(
            self.sender, "salon_1"
        )

        self.assertEqual(
            self.session_store.get_state(self.sender),
            ConversationState.SELECT_APPOINTMENT
        )

        self.assertEqual(
            self.session["termin_map"],
            {1: ("2027-01-10", "09:00", "09:30")}
        )

    async def test_successful_booking(self):

        self.session["service_id"] = "service_1"
        self.session["termin_map"] = {
            1: ("2027-01-10", "09:00", "09:30")
        }

        self.booking_service.book_appointment.return_value = True
        self.salon_repository.get_service_name.return_value = "Šišanje"

        await self.handlers.book_appointment(
            self.sender, "1", "salon_1"
        )

        self.booking_service.book_appointment.assert_called_once_with(
            "salon_1",
            "2027-01-10",
            "09:00",
            "09:30",
            self.sender,
            "service_1"
        )

        self.assertEqual(
            self.session_store.get_state(self.sender),
            ConversationState.IDLE
        )

        self.assertFalse(self.session["processing"])

    async def test_invalid_appointment(self):

        self.session["termin_map"] = {}

        await self.handlers.book_appointment(
            self.sender, "99", "salon_1"
        )

        self.booking_service.book_appointment.assert_not_called()

        self.assertFalse(self.session["processing"])

        self.send_text.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()