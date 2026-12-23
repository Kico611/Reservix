import unittest
from unittest.mock import MagicMock

from repositories.salon_repository import SalonRepository


class TestSalonRepository(unittest.TestCase):

    def setUp(self):
        self.db = MagicMock()
        self.repository = SalonRepository(self.db)

    def test_get_all_salons(self):
        doc = MagicMock()
        doc.id = "salon_1"
        doc.to_dict.return_value = {
            "naziv": "Beauty Studio"
        }

        self.db.collection.return_value.stream.return_value = [
            doc
        ]

        result = self.repository.get_all_salons()

        self.assertEqual(result, [
            {
                "id": "salon_1",
                "naziv": "Beauty Studio"
            }
        ])

        self.db.collection.assert_called_once_with("saloni")

    def test_get_salon(self):
        doc = MagicMock()
        doc.exists = True
        doc.id = "salon_1"
        doc.to_dict.return_value = {
            "naziv": "Beauty Studio"
        }

        self.db.collection.return_value \
            .document.return_value \
            .get.return_value = doc

        result = self.repository.get_salon("salon_1")

        self.assertEqual(result["naziv"], "Beauty Studio")
        self.assertEqual(result["id"], "salon_1")

    def test_salon_not_found(self):
        doc = MagicMock()
        doc.exists = False

        self.db.collection.return_value \
            .document.return_value \
            .get.return_value = doc

        result = self.repository.get_salon("unknown")

        self.assertIsNone(result)

    def test_get_salon_services(self):
        doc = MagicMock()
        doc.id = "service_1"
        doc.to_dict.return_value = {
            "naziv": "Pedikura",
            "trajanje": 45,
            "cijena": 30
        }

        self.db.collection.return_value \
            .document.return_value \
            .collection.return_value \
            .stream.return_value = [doc]

        result = self.repository.get_salon_services(
            "salon_1"
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["naziv"], "Pedikura")
        self.assertEqual(result[0]["trajanje"], 45)


if __name__ == "__main__":
    unittest.main()