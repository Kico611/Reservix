import unittest
from datetime import datetime, timedelta, timezone
from services.postgres.booking.slot_packing import free_segments, packed_intervals, exact_interval


def at(hour, minute=0, second=0):
    return datetime(2027, 1, 18, hour, minute, second, tzinfo=timezone.utc)


class TestSlotPacking(unittest.TestCase):
    def test_reanchor_after_booking(self):
        slots = packed_intervals([(at(9), at(13))], [(at(10, 30), at(11, 15))], 30, at(8))
        self.assertEqual([s for s, _ in slots], [at(9), at(9, 30), at(10), at(11, 15), at(11, 45), at(12, 15)])

    def test_duration_per_employee(self):
        for duration, expected in [(15, 12), (30, 6), (45, 4), (60, 3), (90, 2)]:
            with self.subTest(duration=duration):
                slots = packed_intervals([(at(9), at(12))], [], duration, at(8))
                self.assertEqual(len(slots), expected)
                self.assertTrue(all(e-s == timedelta(minutes=duration) for s,e in slots))

    def test_busy_spanning_shifts_and_full_day(self):
        work = [(at(9), at(12)), (at(13), at(16))]
        busy = [(at(8), at(9, 30)), (at(11), at(14)), (at(15), at(17))]
        self.assertEqual(list(free_segments(work, busy)), [(at(9, 30),at(11)), (at(14),at(15))])
        self.assertEqual(packed_intervals(work, [(at(8),at(17))], 30, at(8)), [])

    def test_short_gap_not_offered(self):
        self.assertEqual(packed_intervals([(at(9), at(10))], [(at(9, 20), at(9, 45))], 30, at(8)), [])

    def test_today_and_minute_alignment(self):
        self.assertEqual(packed_intervals([(at(9), at(10, 30))], [], 30, at(9, 7)), [(at(9, 30),at(10)),(at(10),at(10,30))])
        self.assertEqual(packed_intervals([(at(9),at(10))], [(at(9),at(9,10,1))], 30, at(8)), [(at(9,11),at(9,41))])

    def test_exact_offer_survives_repacking(self):
        work = [(at(9),at(13))]
        offer = at(10, 20)
        self.assertIn((offer,at(10,50)), packed_intervals(work,[(at(9),offer)],30,at(8)))
        self.assertNotIn(offer,[s for s,_ in packed_intervals(work,[],30,at(8))])
        self.assertEqual(exact_interval(work,[],30,at(8),offer), [(offer,at(10,50))])

    def test_exact_rejects_overlap_past_or_outside(self):
        work = [(at(9),at(12))]
        self.assertEqual(exact_interval(work,[(at(10,30),at(11))],30,at(8),at(10,15)), [])
        self.assertEqual(exact_interval(work,[],30,at(10),at(9,30)), [])
        self.assertEqual(exact_interval(work,[],30,at(8),at(11,45)), [])
        self.assertEqual(exact_interval(work,[],30,at(8),at(9,0,1)), [])
        self.assertEqual(exact_interval(work,[(at(10),at(11))],30,at(8),at(9,30)), [(at(9,30),at(10))])

    def test_invalid_duration(self):
        with self.assertRaises(ValueError):
            packed_intervals([], [], 0, at(8))
        with self.assertRaises(ValueError):
            exact_interval([], [], 0, at(8), at(9))
