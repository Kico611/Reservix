import unittest
from unittest.mock import MagicMock
from services.availability_service import AvailabilityService
from datetime import date, timedelta
from services.availability_service import generiraj_slobodne_termini


class TestAvailability(unittest.TestCase):

    def test_available_slots(self):
        tomorrow = date.today() + timedelta(days=1)

        slots = generiraj_slobodne_termini(
            pocetak="09:00",
            kraj="11:00",
            zauzeti=[],
            trajanje=30,
            datum=tomorrow
        )

        self.assertEqual(len(slots), 4)

        self.assertEqual(
            slots[0],
            {"vrijeme": "09:00", "do": "09:30"}
        )

    def test_occupied_slot(self):
        tomorrow = date.today() + timedelta(days=1)

        slots = generiraj_slobodne_termini(
            pocetak="09:00",
            kraj="11:00",
            zauzeti=[
                {"od": "09:30", "do": "10:00"}
            ],
            trajanje=30,
            datum=tomorrow
        )

        times = [slot["vrijeme"] for slot in slots]

        self.assertEqual(
            times,
            ["09:00", "10:00", "10:30"]
        )

class TestAvailabilityService(unittest.TestCase):

    def setUp(self):

        self.schedule_repository = MagicMock()
        self.salon_repository = MagicMock()

        self.service = AvailabilityService(
            self.schedule_repository,
            self.salon_repository
        )

    def test_get_appointments(self):

        tomorrow = date.today() + timedelta(days=1)

        self.salon_repository.get_salon_services.return_value = [
            {
                "id": "service_1",
                "trajanje": 30
            }
        ]

        self.schedule_repository.get_schedule.return_value = [
            {
                "datum": tomorrow.isoformat(),
                "pocetak_rada": "09:00",
                "kraj_rada": "11:00",
                "zauzeti_termini": [],
                "pauze": []
            }
        ]

        result = self.service.get_appointments(
            "salon_1",
            "service_1"
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["termini"]), 4)

    def test_past_dates_are_excluded(self):

        yesterday = date.today() - timedelta(days=1)

        self.salon_repository.get_salon_services.return_value = []

        self.schedule_repository.get_schedule.return_value = [
            {
                "datum": yesterday.isoformat(),
                "pocetak_rada": "09:00",
                "kraj_rada": "17:00"
            }
        ]

        result = self.service.get_appointments("salon_1")

        self.assertEqual(result, [])

if __name__ == "__main__":
    unittest.main()