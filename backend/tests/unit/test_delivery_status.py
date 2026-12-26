import unittest
from itertools import permutations

from integrations.whatsapp.v2.delivery_status import DeliveryStatus, effective_delivery_status


class TestDeliveryStatus(unittest.TestCase):
    def test_no_evidence(self):
        self.assertIsNone(effective_delivery_status([]))

    def test_each_status_individually(self):
        for status in DeliveryStatus:
            with self.subTest(status=status):
                self.assertEqual(effective_delivery_status([status]), status)

    def test_read_is_order_independent(self):
        for order in permutations(DeliveryStatus):
            self.assertEqual(effective_delivery_status(order), DeliveryStatus.READ)

    def test_delivered_overrides_failure(self):
        self.assertEqual(effective_delivery_status(["failed", "delivered", "sent"]),
                         DeliveryStatus.DELIVERED)

    def test_failure_without_delivery(self):
        self.assertEqual(effective_delivery_status(["accepted", "sent", "failed"]),
                         DeliveryStatus.FAILED)

    def test_duplicates_and_late_sent(self):
        self.assertEqual(effective_delivery_status(["delivered", "sent", "sent", "accepted"]),
                         DeliveryStatus.DELIVERED)

    def test_invalid_status(self):
        with self.assertRaises(ValueError):
            effective_delivery_status(["invalid"])
