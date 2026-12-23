import unittest
from unittest.mock import MagicMock, AsyncMock

from conversations.engine import ConversationEngine
from conversations.handlers import ConversationHandlers
from conversations.session_store import SessionStore
from conversations.states import ConversationState


class TestConversationEngine(unittest.IsolatedAsyncioTestCase):

    def setUp(self):

        self.session_store = SessionStore()

        self.handlers = MagicMock(
            spec=ConversationHandlers
        )

        self.salon_repository = MagicMock()
        self.send_text = AsyncMock()

        self.sender = "38760000000"

        self.session = self.session_store.touch(
            self.sender
        )

        self.salon_repository.get_all_salons.return_value = [
            {"id": "salon_1", "naziv": "Beauty Studio"}
        ]

        self.engine = ConversationEngine(
            session_store=self.session_store,
            handlers=self.handlers,
            salon_repository=self.salon_repository,
            send_text=self.send_text
        )

    async def test_idle_state(self):

        await self.engine.process_message(
            self.sender, "Pozdrav"
        )

        self.handlers.show_salons.assert_awaited_once_with(
            self.sender
        )

    async def test_restart_booking(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_APPOINTMENT
        )

        await self.engine.process_message(
            self.sender, " TERMIN "
        )

        self.handlers.show_salons.assert_awaited_once_with(
            self.sender
        )

    async def test_cancel_command(self):

        await self.engine.process_message(
            self.sender, "otkaži"
        )

        self.handlers.show_reservations.assert_awaited_once_with(
            self.sender
        )

    async def test_select_salon(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_SALON
        )

        self.session["salon_map"] = {
            1: "salon_1"
        }

        await self.engine.process_message(
            self.sender, "1"
        )

        self.assertEqual(
            self.session["salon_id"], "salon_1"
        )

        self.handlers.show_services.assert_awaited_once_with(
            self.sender, "salon_1"
        )

    async def test_invalid_salon_selection(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_SALON
        )

        self.session["salon_map"] = {
            1: "salon_1"
        }

        await self.engine.process_message(
            self.sender, "99"
        )

        self.handlers.show_services.assert_not_called()
        self.send_text.assert_awaited_once()

    async def test_select_service(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_SERVICE
        )

        self.session["salon_id"] = "salon_1"

        self.session["service_map"] = {
            1: "service_1"
        }

        await self.engine.process_message(
            self.sender, "1"
        )

        self.assertEqual(
            self.session["service_id"], "service_1"
        )

        self.assertEqual(
            self.session_store.get_state(self.sender),
            ConversationState.LOADING_APPOINTMENTS
        )

        self.handlers.show_appointments.assert_awaited_once_with(
            self.sender, "salon_1"
        )

    async def test_select_appointment(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_APPOINTMENT
        )

        self.session["salon_id"] = "salon_1"

        await self.engine.process_message(
            self.sender, "2"
        )

        self.handlers.book_appointment.assert_awaited_once_with(
            self.sender, "2", "salon_1"
        )

    async def test_cancel_reservation_selection(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_CANCELLATION
        )

        await self.engine.process_message(
            self.sender, "1"
        )

        self.handlers.cancel_reservation.assert_awaited_once_with(
            self.sender, "1"
        )

    async def test_back_with_single_service(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_APPOINTMENT
        )

        self.session["salon_id"] = "salon_1"

        self.salon_repository.get_salon_services.return_value = [
            {"id": "service_1"}
        ]

        await self.engine.process_message(
            self.sender, "0"
        )

        self.handlers.show_salons.assert_awaited_once_with(
            self.sender
        )

    async def test_back_with_multiple_services(self):

        self.session_store.set_state(
            self.sender,
            ConversationState.SELECT_APPOINTMENT
        )

        self.session["salon_id"] = "salon_1"

        self.salon_repository.get_salon_services.return_value = [
            {"id": "service_1"},
            {"id": "service_2"}
        ]

        await self.engine.process_message(
            self.sender, "0"
        )

        self.handlers.show_services.assert_awaited_once_with(
            self.sender, "salon_1"
        )


if __name__ == "__main__":
    unittest.main()