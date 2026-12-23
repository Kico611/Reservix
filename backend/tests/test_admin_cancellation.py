import unittest
from unittest.mock import MagicMock, AsyncMock, patch

from services.booking_service import BookingService
from repositories.booking_repository import BookingRepository


class TestAdminCancellation(unittest.IsolatedAsyncioTestCase):

    def setUp(self):

        self.booking_repository = MagicMock()
        self.salon_repository = MagicMock()
        self.send_text = AsyncMock(return_value=True)

        self.service = BookingService(
            self.booking_repository,
            self.salon_repository,
            send_text=self.send_text
        )

        self.booking_repository.cancel_reservation_from_admin.return_value = {
            "rezervirao": "38760000000",
            "usluga_id": "service_1"
        }

        self.salon_repository.get_service_name.return_value = (
            "Šišanje"
        )

        self.salon_repository.get_salon.return_value = {
            "naziv": "Beauty Studio"
        }

        self.args = (
            "salon_1",
            "38760000000",
            "09:00",
            "09:30",
            "2027-01-10"
        )

    async def test_successful_admin_cancellation(self):

        result = await self.service.cancel_reservation_from_admin(
            *self.args
        )

        self.assertTrue(result)

        self.booking_repository.cancel_reservation_from_admin \
            .assert_called_once_with(*self.args)

        self.send_text.assert_awaited_once()

        receiver, message = self.send_text.call_args.args

        self.assertEqual(receiver, "38760000000")
        self.assertIn("otkazan", message)
        self.assertIn("Beauty Studio", message)

    async def test_reservation_not_found(self):

        self.booking_repository.cancel_reservation_from_admin.return_value = None

        result = await self.service.cancel_reservation_from_admin(
            *self.args
        )

        self.assertFalse(result)
        self.send_text.assert_not_awaited()

    async def test_notification_failure(self):

        self.send_text.return_value = False

        result = await self.service.cancel_reservation_from_admin(
            *self.args
        )

        self.assertTrue(result)


class TestAdminCancellationRepository(unittest.TestCase):

    def setUp(self):

        self.db = MagicMock()
        self.repository = BookingRepository(self.db)

        self.salon_ref = (
            self.db.collection.return_value
            .document.return_value
        )

        self.schedule_ref = MagicMock()
        self.reservations_ref = MagicMock()

        self.salon_ref.collection.side_effect = {
            "raspored": self.schedule_ref,
            "rezervacije": self.reservations_ref
        }.__getitem__

        self.args = (
            "salon_1",
            "38760000000",
            "09:00",
            "09:30",
            "2027-01-10"
        )

    @patch(
        "repositories.booking_repository.firestore.transactional",
        side_effect=lambda func: func
    )
    def test_atomic_cancellation(self, mock_transactional):

        target = {
            "od": "09:00",
            "do": "09:30",
            "rezervirao": "38760000000",
            "usluga_id": "service_1"
        }

        other = {
            "od": "10:00",
            "do": "10:30",
            "rezervirao": "other_user"
        }

        schedule_doc = MagicMock()
        schedule_doc.exists = True

        schedule_doc.to_dict.return_value = {
            "zauzeti_termini": [target, other]
        }

        schedule_document = self.schedule_ref.document.return_value
        schedule_document.get.return_value = schedule_doc

        reservation_doc = MagicMock()

        reservation_doc.to_dict.return_value = {
            **target,
            "datum": "2027-01-10"
        }

        self.reservations_ref.stream.return_value = [
            reservation_doc
        ]

        result = self.repository.cancel_reservation_from_admin(
            *self.args
        )

        transaction = self.db.transaction.return_value

        self.assertEqual(result, target)

        transaction.update.assert_called_once_with(
            schedule_document,
            {"zauzeti_termini": [other]}
        )

        transaction.delete.assert_called_once_with(
            reservation_doc.reference
        )

    @patch(
        "repositories.booking_repository.firestore.transactional",
        side_effect=lambda func: func
    )
    def test_schedule_not_found(self, mock_transactional):

        schedule_doc = MagicMock()
        schedule_doc.exists = False

        self.schedule_ref.document.return_value \
            .get.return_value = schedule_doc

        result = self.repository.cancel_reservation_from_admin(
            *self.args
        )

        self.assertIsNone(result)

        transaction = self.db.transaction.return_value

        transaction.update.assert_not_called()
        transaction.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()