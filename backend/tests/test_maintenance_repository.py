import unittest

from datetime import date, timedelta
from unittest.mock import MagicMock

from repositories.maintenance_repository import MaintenanceRepository


class TestMaintenanceRepository(unittest.TestCase):

    def setUp(self):

        self.db = MagicMock()
        self.repository = MaintenanceRepository(self.db)

        self.saloni_ref = self.db.collection.return_value
        self.salon_ref = self.saloni_ref.document.return_value

        self.schedule_ref = MagicMock()
        self.reservations_ref = MagicMock()

        self.salon_ref.collection.side_effect = {
            "raspored": self.schedule_ref,
            "rezervacije": self.reservations_ref
        }.__getitem__

        salon_doc = MagicMock()
        salon_doc.id = "salon_1"

        self.saloni_ref.stream.return_value = [salon_doc]
        self.schedule_ref.stream.return_value = []
        self.reservations_ref.stream.return_value = []

    def test_delete_expired_schedule(self):

        yesterday = date.today() - timedelta(days=1)

        doc = MagicMock()
        doc.id = yesterday.isoformat()

        self.schedule_ref.stream.return_value = [doc]

        result = self.repository.cleanup_expired_data()

        self.assertEqual(result["deleted_schedules"], 1)

        self.schedule_ref.document.assert_called_once_with(
            doc.id
        )

        self.schedule_ref.document.return_value.delete \
            .assert_called_once()

    def test_preserve_future_schedule(self):

        tomorrow = date.today() + timedelta(days=1)

        doc = MagicMock()
        doc.id = tomorrow.isoformat()

        self.schedule_ref.stream.return_value = [doc]

        result = self.repository.cleanup_expired_data()

        self.assertEqual(result["deleted_schedules"], 0)

        self.schedule_ref.document.assert_not_called()

    def test_delete_expired_reservation(self):

        yesterday = date.today() - timedelta(days=1)

        doc = MagicMock()
        doc.id = "reservation_1"

        doc.to_dict.return_value = {
            "datum": yesterday.isoformat()
        }

        self.reservations_ref.stream.return_value = [doc]

        result = self.repository.cleanup_expired_data()

        self.assertEqual(
            result["deleted_reservations"], 1
        )

        self.reservations_ref.document.return_value.delete \
            .assert_called_once()

    def test_preserve_future_reservation(self):

        tomorrow = date.today() + timedelta(days=1)

        doc = MagicMock()
        doc.id = "reservation_1"

        doc.to_dict.return_value = {
            "datum": tomorrow.isoformat()
        }

        self.reservations_ref.stream.return_value = [doc]

        result = self.repository.cleanup_expired_data()

        self.assertEqual(
            result["deleted_reservations"], 0
        )

        self.reservations_ref.document.assert_not_called()


if __name__ == "__main__":
    unittest.main()