import unittest
from unittest.mock import MagicMock

from repositories.schedule_repository import ScheduleRepository


class TestScheduleRepository(unittest.TestCase):

    def setUp(self):
        self.db = MagicMock()
        self.repository = ScheduleRepository(self.db)

    def test_get_schedule(self):

        doc = MagicMock()
        doc.id = "2027-01-10"

        doc.to_dict.return_value = {
            "pocetak_rada": "09:00",
            "kraj_rada": "17:00",
            "pauze": [],
            "zauzeti_termini": []
        }

        self.db.collection.return_value \
            .document.return_value \
            .collection.return_value \
            .stream.return_value = [doc]

        result = list(
            self.repository.get_schedule("salon_1")
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["datum"], "2027-01-10")
        self.assertEqual(result[0]["pocetak_rada"], "09:00")
        self.assertEqual(result[0]["kraj_rada"], "17:00")

    def test_empty_schedule(self):

        self.db.collection.return_value \
            .document.return_value \
            .collection.return_value \
            .stream.return_value = []

        result = list(
            self.repository.get_schedule("salon_1")
        )

        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()