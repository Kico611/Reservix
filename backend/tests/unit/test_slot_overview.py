import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from messages.date_formatter import format_date
from conversations.v2.slot_overview import build_overview, first_available_days, units, OVERVIEW_BUDGET


def make_slot(day, hour, minute=0):
    local = datetime.combine(day, datetime.min.time(), tzinfo=ZoneInfo('Europe/Sarajevo')).replace(hour=hour, minute=minute)
    return SimpleNamespace(local_start=local, starts_at=local.astimezone(timezone.utc))


def render(slots, **overrides):
    args = dict(salon_name='Barber Studio', employee_name='Marko', service_name='Šišanje', horizon_days=30)
    args.update(overrides)
    return build_overview(slots, **args)


class TestSlotOverview(unittest.TestCase):
    def test_croatian_date(self):
        self.assertEqual(format_date(date(2027,1,18)), 'Ponedjeljak, 18. siječnja')
        self.assertEqual(format_date(date(2026,12,31), include_year=True), 'Četvrtak, 31. prosinca 2026.')
        self.assertEqual(format_date(date(2026,6,3)), 'Srijeda, 3. lipnja')

    def test_grouping_and_compact_header(self):
        d = date(2027,1,18)
        slots = [make_slot(d,9), make_slot(d,11), make_slot(d,12), make_slot(d+timedelta(days=1),15)]
        visible, text = render(slots)
        self.assertEqual(visible, slots)
        self.assertEqual(text.count('Marko'), 1)
        self.assertEqual(text.count('Šišanje'), 1)
        self.assertIn('*09:00*, *11:00*', text)
        self.assertIn('🌙 Popodne:\n*12:00*', text)
        self.assertIn('Utorak, 19. siječnja', text)
        self.assertIn('*15:00*', text)
        self.assertNotIn('KM', text)

    def test_seven_available_days_skip_and_order(self):
        d = date(2027,1,18)
        slots = [make_slot(d+timedelta(days=i),15) for i in [0,2,4,5,7,8,9,10,11]]
        self.assertEqual(first_available_days(reversed(slots)), slots[:7])
        visible,text = render(slots)
        self.assertEqual(visible, slots[:7])
        self.assertNotIn('Stranica', text)
        self.assertNotIn('dalje', text)
        self.assertIn('osvježi', text)
        self.assertEqual(first_available_days(slots[1:]), slots[1:8])

    def test_dense_days_compressed_without_hidden_choices(self):
        d = date(2027,1,18)
        slots = [make_slot(d+timedelta(days=i),h,m) for i in range(7) for h in range(8,18) for m in range(0,60,15)]
        visible,text = render(slots)
        self.assertEqual(visible,slots)
        self.assertLessEqual(units(text),OVERVIEW_BUDGET)
        self.assertNotIn('samo dio',text)
        self.assertNotIn('1️⃣',text)
        self.assertIn('17:45',text)

    def test_extreme_density_is_explicitly_limited(self):
        d = date(2027,1,18)
        slots = [make_slot(d+timedelta(days=i),h,m) for i in range(7) for h in range(7,22) for m in range(60)]
        visible,text = render(slots,salon_name='S'*300,employee_name='E'*300,service_name='U'*300)
        self.assertGreater(len(visible),0)
        self.assertLess(len(visible),len(slots))
        self.assertEqual(visible,slots[:len(visible)])
        self.assertLessEqual(units(text),OVERVIEW_BUDGET)
        self.assertIn('samo dio',text)
        from conversations.v2.slot_overview import format_body
        self.assertIn(format_body(visible), text)
        self.assertNotIn(format_body(visible + [slots[len(visible)]]), text)

    def test_empty_overview(self):
        visible,text = render([])
        self.assertEqual(visible,[])
        self.assertIn('nema slobodnih termina',text)
        self.assertNotIn('broj termina',text)
        self.assertIn('*Natrag*',text)

    def test_no_numbers_or_keycap_emojis(self):
        d = date(2027,1,18)
        visible,text = render([make_slot(d,9),make_slot(d,10)])
        self.assertEqual(len(visible),2)
        self.assertIn('*09:00*, *10:00*', text)
        self.assertNotIn('\u20e3',text)
        self.assertNotIn('1. 09:00',text)
        self.assertIn('sutra u 15:30',text)
