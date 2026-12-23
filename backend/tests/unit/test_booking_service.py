import unittest
from unittest.mock import MagicMock

from services.booking_service import BookingService


class TestBookingService(unittest.TestCase):

    def setUp(self):

        self.booking_repository = MagicMock()
        self.salon_repository = MagicMock()

        self.service = BookingService(
            self.booking_repository,
            self.salon_repository
        )

    def test_book_appointment(self):

        self.booking_repository.book_appointment.return_value = True

        result = self.service.book_appointment(
            "salon_1",
            "2027-01-10",
            "09:00",
            "09:30",
            "38760000000",
            "service_1"
        )

        self.assertTrue(result)

        self.booking_repository.book_appointment.assert_called_once_with(
            "salon_1",
            "2027-01-10",
            "09:00",
            "09:30",
            "38760000000",
            "service_1"
        )

    def test_get_user_reservations(self):

        self.salon_repository.get_all_salons.return_value = [
            {
                "id": "salon_1",
                "naziv": "Beauty Studio"
            }
        ]

        self.booking_repository.get_user_reservations.return_value = [
            {
                "termin_broj": "123",
                "datum": "2027-01-10",
                "od": "09:00",
                "do": "09:30"
            }
        ]

        result = self.service.get_user_reservations(
            "38760000000"
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["salon_id"], "salon_1")
        self.assertEqual(
            result[0]["salon_naziv"], "Beauty Studio"
        )

    def test_no_reservations(self):

        self.salon_repository.get_all_salons.return_value = [
            {"id": "salon_1", "naziv": "Beauty Studio"}
        ]

        self.booking_repository.get_user_reservations.return_value = []

        result = self.service.get_user_reservations(
            "38760000000"
        )

        self.assertEqual(result, [])

    def test_cancel_reservation(self):

        self.booking_repository.cancel_reservation_by_number.return_value = True

        result = self.service.cancel_reservation(
            "salon_1",
            "123"
        )

        self.assertTrue(result)

        self.booking_repository.cancel_reservation_by_number.assert_called_once_with(
            "salon_1",
            "123"
        )


if __name__ == "__main__":
    unittest.main()