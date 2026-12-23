import unittest
from unittest.mock import patch

from conversations.states import ConversationState
from conversations.session_store import SessionStore


class TestSessionStore(unittest.TestCase):

    def setUp(self):
        self.store = SessionStore(timeout=600)
        self.sender = "38760000000"

    def test_create_session(self):

        session = self.store.touch(self.sender)

        self.assertEqual(
            session["step"],
            ConversationState.IDLE
        )

        self.assertIn("timestamp", session)

    def test_change_state(self):

        self.store.touch(self.sender)

        self.store.set_state(
            self.sender,
            ConversationState.SELECT_SALON
        )

        self.assertEqual(
            self.store.get_state(self.sender),
            ConversationState.SELECT_SALON
        )

    def test_preserve_session_context(self):

        session = self.store.touch(self.sender)
        session["salon_id"] = "salon_1"

        self.store.touch(self.sender)

        self.assertEqual(
            self.store.get_session(self.sender)["salon_id"],
            "salon_1"
        )

    @patch("conversations.session_store.time")
    def test_cleanup_expired_sessions(self, mock_time):

        mock_time.return_value = 1000
        self.store.touch(self.sender)

        mock_time.return_value = 1700

        removed = self.store.cleanup_expired()

        self.assertEqual(removed, 1)

        with self.assertRaises(KeyError):
            self.store.get_session(self.sender)

    @patch("conversations.session_store.time")
    def test_active_session_is_preserved(self, mock_time):

        mock_time.return_value = 1000
        self.store.touch(self.sender)

        mock_time.return_value = 1400
        removed = self.store.cleanup_expired()

        self.assertEqual(removed, 0)

        self.assertEqual(
            self.store.get_state(self.sender),
            ConversationState.IDLE
        )


if __name__ == "__main__":
    unittest.main()