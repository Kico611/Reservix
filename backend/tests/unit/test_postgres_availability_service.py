import unittest

from datetime import date, time, datetime, timezone
from zoneinfo import ZoneInfo

from services.postgres.booking.availability_service import (
    generate_free_intervals,
    merge_intervals,
    local_datetime_to_utc,
)


def at(hour, minute=0):

    return datetime(
        2027, 1, 18,
        hour, minute,
        tzinfo=timezone.utc
    )


class TestPostgresAvailabilityService(unittest.TestCase):

    def test_overlapping_busy_intervals(self):

        slots = generate_free_intervals(
            working_intervals=[
                (at(9), at(12))
            ],
            busy_intervals=[
                (at(9, 30), at(10)),
                (at(9, 45), at(10, 15))
            ],
            duration_minutes=30,
            step_minutes=15,
            not_before=at(8)
        )

        self.assertEqual(
            [start for start, end in slots],
            [
                at(9),
                at(10, 15),
                at(10, 30),
                at(10, 45),
                at(11),
                at(11, 15),
                at(11, 30)
            ]
        )

    def test_service_cannot_cross_shift_break(self):

        slots = generate_free_intervals(
            working_intervals=[
                (at(8), at(8, 20)),
                (at(8, 30), at(8, 50))
            ],
            busy_intervals=[],
            duration_minutes=30,
            step_minutes=15,
            not_before=at(7)
        )

        self.assertEqual(slots, [])

    def test_past_slots_are_excluded(self):

        slots = generate_free_intervals(
            working_intervals=[
                (at(9), at(10, 30))
            ],
            busy_intervals=[],
            duration_minutes=30,
            step_minutes=15,
            not_before=at(9, 7)
        )

        self.assertEqual(
            [start for start, end in slots],
            [
                at(9, 15),
                at(9, 30),
                at(9, 45),
                at(10)
            ]
        )

    def test_adjacent_intervals_are_merged(self):

        intervals = merge_intervals([
            (at(9, 15), at(9, 45)),
            (at(9), at(9, 15))
        ])

        self.assertEqual(
            intervals,
            [(at(9), at(9, 45))]
        )

        slots = generate_free_intervals(
            working_intervals=intervals,
            busy_intervals=[],
            duration_minutes=30,
            step_minutes=15,
            not_before=at(8)
        )

        self.assertEqual(
            slots,
            [
                (at(9), at(9, 30)),
                (at(9, 15), at(9, 45))
            ]
        )

    def test_invalid_parameters(self):

        with self.assertRaises(ValueError):

            generate_free_intervals(
                working_intervals=[
                    (at(9), at(12))
                ],
                busy_intervals=[],
                duration_minutes=0,
                step_minutes=15,
                not_before=at(8)
            )

        with self.assertRaises(ValueError):

            generate_free_intervals(
                working_intervals=[
                    (at(9), at(12))
                ],
                busy_intervals=[],
                duration_minutes=30,
                step_minutes=0,
                not_before=at(8)
            )

        with self.assertRaises(ValueError):

            merge_intervals([
                (at(12), at(9))
            ])

        with self.assertRaises(ValueError):

            merge_intervals([
                (
                    datetime(2027, 1, 18, 9),
                    datetime(2027, 1, 18, 10)
                )
            ])

    def test_dst_invalid_local_times(self):

        salon_timezone = ZoneInfo(
            "Europe/Sarajevo"
        )

        # Prelazak na ljetno racunanje vremena
        self.assertIsNone(
            local_datetime_to_utc(
                date(2027, 3, 28),
                time(2, 30),
                salon_timezone
            )
        )

        # Prelazak na zimsko racunanje vremena
        self.assertIsNone(
            local_datetime_to_utc(
                date(2027, 10, 31),
                time(2, 30),
                salon_timezone
            )
        )

        # Standardno zimsko vrijeme
        self.assertEqual(
            local_datetime_to_utc(
                date(2027, 1, 18),
                time(9),
                salon_timezone
            ),
            at(8)
        )

    def test_service_duration_across_dst(self):

        salon_timezone = ZoneInfo(
            "Europe/Sarajevo"
        )

        target_date = date(2027, 3, 28)

        starts_at = local_datetime_to_utc(
            target_date,
            time(1, 30),
            salon_timezone
        )

        ends_at = local_datetime_to_utc(
            target_date,
            time(4),
            salon_timezone
        )

        slots = generate_free_intervals(
            working_intervals=[
                (starts_at, ends_at)
            ],
            busy_intervals=[],
            duration_minutes=60,
            step_minutes=30,
            not_before=starts_at
        )

        self.assertEqual(len(slots), 2)

        for start, end in slots:

            self.assertEqual(
                (end - start).total_seconds(),
                3600
            )


if __name__ == "__main__":
    unittest.main()