import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from services.postgres.messaging.reminder_policy import eligible_due_at


class TestReminderPolicy(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 18, 10, tzinfo=timezone.utc)
        channel, salon = uuid4(), uuid4()
        self.params = dict(enabled=True, lead_minutes=1440, channel_id=channel,
                           channel_type="dedicated", channel_status="active",
                           active_salon_ids=[salon], salon_id=salon,
                           appointment_channel_id=channel, appointment_status="confirmed",
                           booked_at=self.now - timedelta(days=2),
                           starts_at=self.now + timedelta(days=1), now=self.now)

    def check(self, **changes):
        return eligible_due_at(**(self.params | changes))

    def test_due_now(self):
        self.assertEqual(self.check(), self.now)

    def test_disabled(self):
        self.assertIsNone(self.check(enabled=False))

    def test_shared_even_with_one_salon(self):
        self.assertIsNone(self.check(channel_type="shared"))

    def test_inactive_channel(self):
        self.assertIsNone(self.check(channel_status="inactive"))

    def test_no_or_wrong_salon(self):
        for salons in ([], [uuid4()], [self.params["salon_id"], uuid4()]):
            with self.subTest(salons=salons):
                self.assertIsNone(self.check(active_salon_ids=salons))

    def test_wrong_or_missing_original_channel(self):
        for channel in (uuid4(), None):
            self.assertIsNone(self.check(appointment_channel_id=channel))

    def test_not_confirmed(self):
        for status in ("cancelled", "completed", "no_show"):
            self.assertIsNone(self.check(appointment_status=status))

    def test_before_due(self):
        self.assertIsNone(self.check(now=self.now - timedelta(seconds=1)))

    def test_catch_up_boundary(self):
        self.assertEqual(self.check(now=self.now + timedelta(minutes=15)), self.now)
        self.assertIsNone(self.check(now=self.now + timedelta(minutes=15, seconds=1)))

    def test_late_booking(self):
        self.assertIsNone(self.check(booked_at=self.now + timedelta(minutes=1),
                                     now=self.now + timedelta(minutes=2)))
        self.assertEqual(self.check(booked_at=self.now), self.now)

    def test_started(self):
        self.assertIsNone(self.check(starts_at=self.now))

    def test_custom_lead(self):
        self.assertEqual(self.check(lead_minutes=120,
                                    starts_at=self.now + timedelta(hours=2)), self.now)

    def test_invalid_lead(self):
        for lead in (0, 59, 10081, True, 60.5):
            with self.assertRaises(ValueError):
                self.check(lead_minutes=lead)

    def test_naive_datetime_rejected(self):
        with self.assertRaises(ValueError):
            self.check(now=self.now.replace(tzinfo=None))

    def test_timezone_and_dst_elapsed_hours(self):
        zone = ZoneInfo("Europe/Sarajevo")
        start = datetime(2027, 3, 28, 10, tzinfo=zone)
        due = start.astimezone(timezone.utc) - timedelta(hours=24)
        self.assertEqual(self.check(starts_at=start, now=due,
                                    booked_at=due - timedelta(days=1)), due)


if __name__ == "__main__":
    unittest.main()
