import unittest

from unittest.mock import patch, MagicMock

from core.firebase import get_firestore_client


class TestFirebase(unittest.TestCase):

    @patch("core.firebase.firestore.client")
    @patch("core.firebase.firebase_admin.get_app")
    def test_existing_firebase_app(
        self,
        mock_get_app,
        mock_client
    ):
        firebase_app = MagicMock()

        mock_get_app.return_value = firebase_app

        result = get_firestore_client()

        mock_client.assert_called_once_with(
            app=firebase_app
        )

        self.assertEqual(
            result,
            mock_client.return_value
        )

    @patch("core.firebase.firestore.client")
    @patch("core.firebase.firebase_admin.initialize_app")
    @patch("core.firebase.credentials.Certificate")
    @patch("core.firebase.firebase_admin.get_app")
    def test_initialize_firebase_app(
        self,
        mock_get_app,
        mock_certificate,
        mock_initialize,
        mock_client
    ):
        mock_get_app.side_effect = ValueError()

        firebase_app = MagicMock()

        mock_initialize.return_value = firebase_app

        result = get_firestore_client()

        mock_certificate.assert_called_once()

        mock_initialize.assert_called_once_with(
            mock_certificate.return_value
        )

        mock_client.assert_called_once_with(
            app=firebase_app
        )

        self.assertEqual(
            result,
            mock_client.return_value
        )


if __name__ == "__main__":
    unittest.main()