import unittest

from messages.formatters import (
    broj_u_emoji,
    formatiraj_datum,
    formatiraj_listu_termina
)


class TestFormatters(unittest.TestCase):

    def test_single_digit_emoji(self):
        self.assertEqual(broj_u_emoji(5), "5️⃣")

    def test_multiple_digit_emoji(self):
        self.assertEqual(broj_u_emoji(23), "2️⃣3️⃣")

    def test_date_format(self):
        result = formatiraj_datum("2026-12-28")

        self.assertEqual(
            result,
            "📌Ponedjeljak, 28.prosinca"
        )

    def test_appointment_list(self):
        termini = [
            {
                "datum": "2026-12-28",
                "termini": [
                    {"vrijeme": "09:00", "do": "09:30"},
                    {"vrijeme": "14:00", "do": "14:30"}
                ]
            }
        ]

        poruka, termin_map = formatiraj_listu_termina(
            "123456789",
            termini,
            "Test Salon"
        )

        self.assertIn("Test Salon", poruka)
        self.assertIn("09:00", poruka)
        self.assertIn("14:00", poruka)
        self.assertIn("Jutro", poruka)
        self.assertIn("Popodne", poruka)

        self.assertEqual(
            termin_map,
            {
                1: ("2026-12-28", "09:00", "09:30"),
                2: ("2026-12-28", "14:00", "14:30")
            }
        )


if __name__ == "__main__":
    unittest.main()