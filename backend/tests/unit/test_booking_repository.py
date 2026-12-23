import unittest

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from repositories.booking_repository import BookingRepository


class TestBookingRepository(unittest.TestCase):

    def setUp(self):
        self.db = MagicMock()
        self.repository = BookingRepository(self.db)

        self.salon_ref = (
            self.db.collection.return_value
            .document.return_value
        )

    def test_get_user_reservations(self):
        tomorrow = date.today() + timedelta(days=1)

        doc = MagicMock()
        doc.to_dict.return_value = {
            "datum": tomorrow.isoformat(),
            "od": "10:00",
            "do": "10:30",
            "rezervirao": "38760000000"
        }

        self.salon_ref.collection.return_value \
            .stream.return_value = [doc]

        result = self.repository.get_user_reservations(
            "38760000000",
            "salon_1"
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["od"], "10:00")

    def test_exclude_other_users_reservations(self):
        tomorrow = date.today() + timedelta(days=1)

        doc = MagicMock()
        doc.to_dict.return_value = {
            "datum": tomorrow.isoformat(),
            "od": "10:00",
            "do": "10:30",
            "rezervirao": "other_user"
        }

        self.salon_ref.collection.return_value \
            .stream.return_value = [doc]

        result = self.repository.get_user_reservations(
            "38760000000",
            "salon_1"
        )

        self.assertEqual(result, [])

    def test_cancel_nonexistent_reservation(self):
        doc = MagicMock()
        doc.exists = False

        self.salon_ref.collection.return_value \
            .document.return_value \
            .get.return_value = doc

        result = self.repository.cancel_reservation_by_number(
            "salon_1",
            "unknown"
        )

        self.assertFalse(result)

    @patch(
        "repositories.booking_repository.firestore.transactional",
        side_effect=lambda func: func
    )
    def test_overlapping_booking_is_rejected(self, mock_transactional):
        doc = MagicMock()
        doc.exists = True
        doc.to_dict.return_value = {
            "zauzeti_termini": [
                {"od": "10:00", "do": "11:00"}
            ]
        }

        self.salon_ref.collection.return_value \
            .document.return_value \
            .get.return_value = doc

        tomorrow = date.today() + timedelta(days=1)

        result = self.repository.book_appointment(
            "salon_1",
            tomorrow.isoformat(),
            "10:30",
            "11:30",
            "38760000000",
            "service_1"
        )

        self.assertFalse(result)

        transaction = self.db.transaction.return_value

        transaction.update.assert_not_called()
        transaction.set.assert_not_called()


if __name__ == "__main__":
    unittest.main()