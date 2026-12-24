import json
import unittest

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from services.postgres import AvailableSlot

from conversations.v2.slot_serializer import (
    serialize_slot,
    deserialize_slot,
)


class TestSlotSerializerV2(unittest.TestCase):

    def setUp(self):

        self.slot = AvailableSlot(
            tenant_id=uuid4(),
            salon_id=uuid4(),
            employee_id=uuid4(),
            employee_name="Marko",
            service_id=uuid4(),
            starts_at=datetime(
                2027, 1, 18, 8, 0,
                tzinfo=timezone.utc
            ),
            ends_at=datetime(
                2027, 1, 18, 8, 30,
                tzinfo=timezone.utc
            ),
            duration_minutes=30,
            price=Decimal("20.50"),
            currency="BAM",
            timezone_name="Europe/Sarajevo"
        )

    def test_round_trip(self):

        serialized = serialize_slot(
            self.slot
        )

        restored = deserialize_slot(
            serialized
        )

        self.assertEqual(
            restored,
            self.slot
        )

        self.assertEqual(
            restored.local_start.hour,
            9
        )

    def test_json_compatible_values(self):

        data = json.loads(
            serialize_slot(self.slot)
        )

        self.assertEqual(
            data["employee_id"],
            str(self.slot.employee_id)
        )

        self.assertEqual(
            data["price"],
            "20.50"
        )

        self.assertEqual(
            data["duration_minutes"],
            30
        )

    def test_slot_without_price(self):

        slot = replace(
            self.slot,
            price=None
        )

        restored = deserialize_slot(
            serialize_slot(slot)
        )

        self.assertIsNone(
            restored.price
        )

        self.assertEqual(
            restored,
            slot
        )


if __name__ == "__main__":
    unittest.main()