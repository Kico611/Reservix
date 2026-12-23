import unittest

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


if __name__ == "__main__":
    unittest.main()