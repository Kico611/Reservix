import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from conversations.v2.slot_text_selection import matching_slots, matching_date_slots


class TestSlotTextSelection(unittest.TestCase):
    def setUp(self):
        self.today = date(2027, 1, 18)
        self.zone = ZoneInfo('Europe/Sarajevo')
        self.slots = [self.slot(0, 9), self.slot(1, 9), self.slot(7, 9), self.slot(0, 15, 30)]

    def slot(self, days, hour, minute=0):
        start = datetime.combine(self.today + timedelta(days=days), datetime.min.time(), self.zone)
        return SimpleNamespace(local_start=start.replace(hour=hour, minute=minute))

    def match(self, text):
        return matching_slots(text, self.slots, self.today)

    def test_date_and_time(self):
        for text in ('danas u 09:00', '18.01. 09:00', '18.1.2027. 9:00', '18.01 09:00'):
            with self.subTest(text=text):
                self.assertEqual(self.match(text), [self.slots[0]])
        self.assertEqual(self.match('SUTRA U 09:00'), [self.slots[1]])
        self.assertEqual(self.match('utorak u 09:00'), [self.slots[1]])

    def test_unique_and_ambiguous(self):
        self.assertEqual(self.match('15:30'), [self.slots[3]])
        self.assertEqual(self.match('u 09:00'), self.slots[:3])
        self.assertEqual(self.match('ponedjeljak 09:00'), [self.slots[0], self.slots[2]])

    def test_reject_number_or_not_displayed(self):
        for text in ('1', '1530', '15', 'sutra u 15:30', '09:15', '25:00', '09:60',
                     '18.01.2028. 09:00', '31.02. 09:00', 'ne 09:00', '15:30 ili 09:00'):
            with self.subTest(text=text):
                self.assertEqual(self.match(text), [])

    def test_dst_repeated_time(self):
        day = date(2027,10,31)
        start = datetime(2027,10,31,2,30,tzinfo=self.zone)
        slots = [SimpleNamespace(local_start=start), SimpleNamespace(local_start=start.replace(fold=1))]
        self.assertEqual(len(matching_slots('31.10. 02:30', slots, day)), 2)
        self.assertIs(matching_slots('31.10.2027. 02:30 UTC+0100', slots, day)[0], slots[1])

    def test_short_hours_and_regional_weekdays(self):
        for text in ('ponedeljak u 9', 'ponedeljak 9', 'ponedjeljak u 9 sati',
                     'PONEDELJAK 09', 'u ponedeljak u 9', 'ponedeljak 9:00'):
            with self.subTest(text=text):
                self.assertEqual(self.match(text), [self.slots[0], self.slots[2]])
        for text in ('sutra 9', 'utorak u 9h', '19.01. 9', '19.1.2027. u 9'):
            with self.subTest(text=text):
                self.assertEqual(self.match(text), [self.slots[1]])
        for text in ('sreda', 'srijedu', 'četvrtak', 'cetvrtak', 'subotu', 'nedelju'):
            self.assertIsNotNone(matching_date_slots(text, self.slots, self.today))
        self.assertEqual(self.match('prekosutra u 9'), [])

    def test_short_hour_ambiguity_and_explicit_times(self):
        evening = self.slot(0, 21)
        slots = self.slots + [evening]
        self.assertEqual(matching_slots('danas u 9', slots, self.today), [slots[0], evening])
        self.assertEqual(matching_slots('danas u 09', slots, self.today), [slots[0]])
        self.assertEqual(matching_slots('danas u 09:00', slots, self.today), [slots[0]])
        self.assertEqual(matching_slots('danas u 21', slots, self.today), [evening])
        self.assertEqual(matching_slots('u 9', slots, self.today), slots[:3] + [evening])
        self.assertEqual(matching_slots('9', slots, self.today), [])
        self.assertEqual(matching_slots('ponedeljak oko 9', slots, self.today), [])
        self.assertEqual(matching_slots('ne ponedeljak 9', slots, self.today), [])
        self.assertEqual(matching_slots('ponedeljak 9 ili 10', slots, self.today), [])

    def test_date_only_narrows_pending_candidates(self):
        pending = [self.slots[0], self.slots[2]]
        self.assertEqual(matching_date_slots('25.01.', pending, self.today), [self.slots[2]])
        self.assertEqual(matching_date_slots('19.01.', pending, self.today), [])
        self.assertEqual(matching_date_slots('ponedeljak', pending, self.today), pending)
        self.assertIsNone(matching_date_slots('09:00', pending, self.today))
        self.assertEqual(self.match('25.01.'), [])


    def test_filters(self):
        from conversations.v2.slot_text_selection import search_slots
        for text, expected in (
            ('danas popodne', [self.slots[3]]),
            ('ponedeljak ujutro', [self.slots[0], self.slots[2]]),
            ('sutra', [self.slots[1]]),
            ('poslije 15', [self.slots[3]]),
            ('posle 3 popodne', [self.slots[3]]),
            ('prije 12', self.slots[:3]),
            ('oko 15:00', [self.slots[3]]),
            ('danas od 15:30', [self.slots[3]]),
            ('danas u 3 popodne', []),
        ):
            with self.subTest(text=text):
                self.assertEqual(search_slots(text, self.slots, self.today), expected)
        for text in ('poslije 4', 'prije 9', 'ne sutra', '1 ili 2', 'oko 25:00'):
            self.assertFalse(search_slots(text, self.slots, self.today))

    def test_first_available_and_exact_not_rounded(self):
        from conversations.v2.slot_text_selection import search_slots
        from datetime import timezone
        for slot in self.slots:
            slot.starts_at = slot.local_start.astimezone(timezone.utc)
        self.assertEqual(search_slots('prvi slobodan termin', list(reversed(self.slots)), self.today), [self.slots[0]])
        self.assertEqual(search_slots('sutra u 9:15', self.slots, self.today), [])
        self.assertEqual(search_slots('sutra popodne', self.slots, self.today), [])
        from conversations.v2.slot_text_selection import time_only
        self.assertTrue(time_only('u 15:30'))
        self.assertFalse(time_only('utorak u 15:30'))


    def test_colloquial_minutes(self):
        from conversations.v2.slot_text_selection import search_slots, is_slot_request
        slots = [self.slot(0, 9, 45), self.slot(7, 9, 45),
                 self.slot(1, 9, 45), self.slot(0, 21, 45), self.slot(0, 9, 5)]
        for text in ('ponedeljak 9 i 45', 'ponedjeljak u 9 i 45', 'u ponedeljak u 9 i 45',
                     'PONEDELJAK 9 I 45?', 'moze li ponedeljak 9 i 45'):
            with self.subTest(text=text):
                self.assertEqual(search_slots(text, slots, self.today), slots[:2])
                self.assertTrue(is_slot_request(text, self.today))
        self.assertEqual(search_slots('sutra 9 i 45', slots, self.today), [slots[2]])
        self.assertEqual(search_slots('danas 9 i 5', slots, self.today), [slots[4]])
        for text in ('ponedeljak 9 i 75', 'ne ponedeljak 9 i 45', '9 i 45 ili 10'):
            self.assertFalse(search_slots(text, slots, self.today))
            self.assertFalse(is_slot_request(text, self.today))

    def test_new_time_request_detection(self):
        from conversations.v2.slot_text_selection import search_slots, is_slot_request, is_change_only
        for text in ('sutra', 'drugi termin sutra', 'ima li sutra?', 'a sutra',
                     'sutra u 22:00', 'poslije 4', 'drugi termin', 'osvježi',
                     'ponedeljak 9 i 45', 'može li petak popodne'):
            self.assertTrue(is_slot_request(text, self.today), text)
        for text in ('1', '15', 'potvrdi', 'POTVRDI ABC12345', 'ne potvrdi',
                     'ne sutra', 'ne 09:00', '09:99', 'ne znam', 'Ivan Marić'):
            self.assertFalse(is_slot_request(text, self.today), text)
        self.assertTrue(is_change_only('Drugi termin?'))
        self.assertEqual(search_slots('drugi termin sutra', self.slots, self.today), [self.slots[1]])
        self.assertEqual(search_slots('ima li sutra?', self.slots, self.today), [self.slots[1]])

    def test_colloquial_half_and_quarter(self):
        from conversations.v2.slot_text_selection import search_slots, is_slot_request, time_only
        slots = [self.slot(0, 10, 30), self.slot(7, 10, 30), self.slot(0, 22, 30),
                 self.slot(0, 9, 30), self.slot(0, 9, 45), self.slot(0, 10, 15),
                 self.slot(1, 15, 30), self.slot(0, 0, 30), self.slot(0, 12, 30)]
        for text in ('ponedeljak 10ipo', 'ponedjeljak 10 i po', 'ponedjeljak u 10ipol',
                     'ponedjeljak 10 i pol', 'ponedjeljak 10 i pola'):
            with self.subTest(text=text):
                self.assertEqual(search_slots(text, slots, self.today), slots[:3])
                self.assertTrue(is_slot_request(text, self.today))
        for text, expected in (
            ('ponedjeljak pola 10', [slots[3]]),
            ('ponedjeljak četvrt do 10', [slots[4]]),
            ('ponedjeljak 10 i četvrt', [slots[5]]),
            ('sutra pola 4', [slots[6]]),
            ('sutra pola 4 popodne', [slots[6]]),
            ('ponedjeljak pola 1', slots[7:]),
            ('ponedjeljak 10:30', slots[:2]),
            ('ponedjeljak 10 i 30', slots[:2]),
            ('ponedjeljak 22ipo', [slots[2]]),
            ('ponedjeljak pola 22', []),
        ):
            with self.subTest(text=text):
                self.assertEqual(search_slots(text, slots, self.today), expected)
                self.assertTrue(is_slot_request(text, self.today))
        self.assertTrue(time_only('10ipo'))
        self.assertTrue(time_only('pola 10'))
        self.assertFalse(time_only('sutra pola 4'))

    def test_conservative_day_typos(self):
        from conversations.v2.slot_text_selection import search_slots, is_slot_request
        for text in ('ponedljak 9', 'ponedjelajk 9', 'ponedjelak 9', 'ponedeljk u 9'):
            with self.subTest(text=text):
                self.assertEqual(search_slots(text, self.slots, self.today), [self.slots[0], self.slots[2]])
                self.assertTrue(is_slot_request(text, self.today))
        for text in ('utroak 9', 'suttra 9', 'suta 9', 'sutar 9'):
            with self.subTest(text=text):
                self.assertEqual(search_slots(text, self.slots, self.today), [self.slots[1]])
        self.assertEqual(matching_date_slots('ponedljak', self.slots, self.today),
                         [self.slots[0], self.slots[2], self.slots[3]])
        for text in ('ne ponedljak 9', 'ne sutra', 'ponedljak 9:99', '18.99. 9',
                     'pola 25', 'pola 0', '25ipo', '10ipo ili 11', 'potvrdi', '9',
                     'ne 10ipo', 'neki nasumicni tekst', 'jutra 9'):
            with self.subTest(text=text):
                self.assertFalse(search_slots(text, self.slots, self.today))
        for text in ('ne ponedljak 9', 'pola 25', 'pola 0', '25ipo', '10ipo ili 11',
                     'potvrdi', '9', 'ne 10ipo', 'jutra 9'):
            self.assertFalse(is_slot_request(text, self.today), text)
