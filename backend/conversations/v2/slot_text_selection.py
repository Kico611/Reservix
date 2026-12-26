"""Resolve natural date/time expressions against displayed offers only."""
import re
import unicodedata
from datetime import timedelta

WEEKDAYS = {
    'ponedjeljak': 0, 'ponedeljak': 0, 'utorak': 1,
    'srijeda': 2, 'sreda': 2, 'srijedu': 2, 'sredu': 2,
    'cetvrtak': 3, 'petak': 4, 'subota': 5, 'subotu': 5,
    'nedjelja': 6, 'nedelja': 6, 'nedjelju': 6, 'nedelju': 6,
    'ponedjeljka': 0, 'ponedeljka': 0, 'utorka': 1,
    'srijede': 2, 'srede': 2, 'cetvrtka': 3, 'petka': 4,
    'subote': 5, 'nedjelje': 6, 'nedelje': 6,
}
TIME = re.compile(
    r'(?:(?P<day>.+?)\s+)?(?:(?P<at>u)\s+)?'
    r'(?P<hour>[0-9]{1,2})(?::(?P<minute>[0-9]{2}))?'
    r'(?:\s*(?P<unit>sati|sat|h))?'
    r'(?:\s+UTC(?P<offset>[+-][0-9]{4}))?', re.IGNORECASE
)
DATE = re.compile(r'([0-9]{1,2})\.([0-9]{1,2})(?:\.([0-9]{4}))?\.?')


def _normalize(value):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', value.casefold())
                           if not unicodedata.combining(c)).split())


CHANGE_PREFIXES = (
    'zelim drugi termin', 'moze li drugi termin', 'moze drugi termin',
    'imate li drugi termin', 'ima li drugi termin', 'drugi termin',
    'promijeni termin', 'promeni termin', 'neki drugi termin',
    'ima li', 'imate li', 'moze li', 'moze', 'a',
)
CHANGE_ONLY = {'drugi termin', 'zelim drugi termin', 'neki drugi termin',
               'promijeni termin', 'promeni termin', 'moze drugi termin',
               'moze li drugi termin'}


def normalize_slot_request(value):
    """Only normalize common, bounded colloquial time syntax."""
    text = _normalize(value).rstrip('?').strip()
    for prefix in CHANGE_PREFIXES:
        if text.startswith(prefix + ' '):
            text = text[len(prefix) + 1:].strip()
            break
    # '9 i 45' means the explicit clock time 09:45, just like '9:45'.
    return re.sub(r'(?<![0-9:.])([0-9]{1,2})\s+i\s+([0-9]{1,2})(?![0-9:.])',
                  lambda m: f'{m[1]}:{int(m[2]):02d}', text)


def is_change_only(value):
    return _normalize(value).rstrip('?').strip() in CHANGE_ONLY


# Limit fuzzy matching to a single weekday word. Never repair digits, dates,
# confirmation words, or entire sentences. Adjacent swaps count as one typo.
def _edit_distance(left, right):
    rows = [list(range(len(right) + 1))]
    for i, a in enumerate(left, 1):
        row = [i]
        for j, b in enumerate(right, 1):
            value = min(rows[i-1][j] + 1, row[j-1] + 1,
                        rows[i-1][j-1] + (a != b))
            if i > 1 and j > 1 and a == right[j-2] and left[i-2] == b:
                value = min(value, rows[i-2][j-2] + 1)
            row.append(value)
        rows.append(row)
    return rows[-1][-1]


def _weekday(day):
    if day in WEEKDAYS:
        return WEEKDAYS[day]
    if not re.fullmatch(r'[a-z]{4,14}', day):
        return None
    # The length limit and unique best match keep this deliberately narrow.
    threshold = 2 if len(day) >= 8 else 1
    scores = {}
    for name, weekday in WEEKDAYS.items():
        if abs(len(name) - len(day)) <= threshold:
            score = _edit_distance(day, name)
            if score <= threshold:
                scores[weekday] = min(scores.get(weekday, score), score)
    if not scores:
        return None
    best = min(scores.values())
    winners = [weekday for weekday, score in scores.items() if score == best]
    return winners[0] if len(winners) == 1 else None


# Relative dates use an explicit list of common typos, not fuzzy guessing.
RELATIVE_TYPOS = {
    'dnas': 'danas', 'daans': 'danas', 'danaas': 'danas',
    'suta': 'sutra', 'suttra': 'sutra', 'sutraa': 'sutra', 'sutar': 'sutra',
    'preksutra': 'prekosutra', 'prekosuta': 'prekosutra',
}


_HALF_AFTER = re.compile(r'(?<![\w:.])([0-9]{1,2})\s*i\s*(po|pol|pola|cetvrt)$')
_HALF_BEFORE = re.compile(r'(?<![\w:.])(pola|pol|cetvrt\s+do)\s+([0-9]{1,2})$')


def _clock_request(text):
    """Return clock spelling and whether a colloquial hour has two readings.

    Keep explicit 09:30 and the existing 9 i 30 behaviour literal. For new
    shorthand, consider both AM/PM only for hours written without a leading zero.
    """
    match = _HALF_AFTER.search(text)
    if match:
        raw, suffix = match.groups()
        hour = int(raw)
        if hour > 23:
            return text, False
        minute = 15 if suffix == 'cetvrt' else 30
        ambiguous = 1 <= hour <= 12 and not raw.startswith('0')
    else:
        match = _HALF_BEFORE.search(text)
        if not match:
            return text, False
        prefix, raw = match.groups()
        target = int(raw)
        if not 1 <= target <= 24:
            return text, False
        hour = target - 1
        minute = 45 if prefix.startswith('cetvrt') else 30
        ambiguous = 1 <= target <= 12 and not raw.startswith('0')
    return text[:match.start()] + f'{hour:02d}:{minute:02d}', ambiguous


def _day_filter(day, today):
    """Return a date predicate, or None for unrecognised date text."""
    day = RELATIVE_TYPOS.get(day, day)
    if day in ('danas', 'sutra', 'prekosutra'):
        target = today + timedelta(days=('danas', 'sutra', 'prekosutra').index(day))
        return lambda date: date == target
    if day.startswith('u '):
        day = day[2:]
    weekday = _weekday(day)
    if weekday is not None:
        return lambda date: date.weekday() == weekday
    match = DATE.fullmatch(day)
    if match is None:
        return None
    d, m, y = match.groups()
    return lambda date: (date.day == int(d) and date.month == int(m)
                         and (y is None or date.year == int(y)))


def matching_date_slots(text, slots, today):
    """A date-only reply is valid only within an outstanding clarification."""
    predicate = _day_filter(_normalize(text), today)
    if predicate is None:
        return None
    return [slot for slot in slots if predicate(slot.local_start.date())]


def matching_slots(text, slots, today):
    """Return zero, one or several matches, without picking between them."""
    clock, ambiguous = _clock_request(normalize_slot_request(text))
    match = TIME.fullmatch(clock)
    if match is None:
        return []
    hour = int(match['hour'])
    minute = int(match['minute'] or 0)
    if hour > 23 or minute > 59:
        return []
    day = (match['day'] or '').strip()
    if day.endswith(' u'):
        day = day[:-2].strip()
    has_at = bool(match['at']) or day == 'u'
    if day == 'u':
        day = ''
    # Never restore the old bare numeric menu selections.
    if match['minute'] is None and not (day or has_at or match['unit']):
        return []
    predicate = _day_filter(day, today) if day else None
    if day and predicate is None:
        return []
    # A colloquial whole hour (e.g. 'u 3') can mean 03:00 or 15:00.
    # Explicit minutes, or a leading zero (e.g. 'u 03'), stay literal.
    hours = {hour}
    if ambiguous:
        hours.add((hour + 12) % 24)
    if match['minute'] is None and len(match['hour']) == 1 and 1 <= hour <= 9:
        hours.add(hour + 12)
    elif match['minute'] is None and hour in (10, 11):
        hours.add(hour + 12)
    result = []
    for slot in slots:
        start = slot.local_start
        if start.hour not in hours or start.minute != minute:
            continue
        if predicate is not None and not predicate(start.date()):
            continue
        if match['offset'] is not None and start.strftime('%z') != match['offset']:
            continue
        result.append(slot)
    return result


PERIODS = {
    'ujutro': (0, 12 * 60), 'jutro': (0, 12 * 60),
    'prijepodne': (0, 12 * 60), 'prepodne': (0, 12 * 60),
    'popodne': (12 * 60, 24 * 60), 'poslijepodne': (12 * 60, 24 * 60),
    'poslepodne': (12 * 60, 24 * 60), 'navecer': (18 * 60, 24 * 60),
}
RANGE = re.compile(
    r'(?:(?P<day>.+?)\s+)?(?P<operator>poslije|posle|nakon|prije|pre|oko|od)\s+'
    r'(?P<hour>[0-9]{1,2})(?::(?P<minute>[0-9]{2}))?(?:\s*(?:sati|sat|h))?'
)


def search_slots(text, slots, today):
    """Exact selections and filters on visible offers; None means unrecognised.

    Filters never book or round to a different time automatically. Bare short
    hour bounds require a day part or an unambiguous 24-hour spelling.
    """
    text = normalize_slot_request(text)
    period = None
    parts = text.rsplit(' ', 1)
    if parts[-1] in PERIODS:
        period = PERIODS[parts[-1]]
        text = parts[0] if len(parts) == 2 else ''
    candidates = list(slots)
    if period:
        candidates = [s for s in candidates if period[0] <=
                      s.local_start.hour * 60 + s.local_start.minute < period[1]]
    if not text:
        return candidates if period else None
    if text in {'prvi slobodan termin', 'prvi slobodan', 'najraniji termin', 'sto ranije'}:
        return sorted(candidates, key=lambda s: s.starts_at)[:1]
    day = _day_filter(text, today)
    if day is not None:
        return [s for s in candidates if day(s.local_start.date())]
    match = RANGE.fullmatch(text)
    if match:
        hour = int(match['hour'])
        minute = int(match['minute'] or 0)
        if hour > 23 or minute > 59:
            return None
        day = _day_filter(match['day'], today) if match['day'] else None
        if match['day'] and day is None:
            return None
        # Do not guess whether "poslije 4" means 04:00 or 16:00.
        if 1 <= hour <= 11 and match['minute'] is None and not match['hour'].startswith('0'):
            if period is None:
                return None
            if period[0] >= 12 * 60:
                hour += 12
        target = hour * 60 + minute
        op = match['operator']
        def within(slot):
            value = slot.local_start.hour * 60 + slot.local_start.minute
            if op in {'poslije', 'posle', 'nakon'}:
                return value > target
            if op == 'od':
                return value >= target
            if op in {'prije', 'pre'}:
                return value < target
            return abs(value - target) <= 30
        return [s for s in candidates if (day is None or day(s.local_start.date())) and within(s)]
    # The exact parser remains the sole authority for exact clock expressions.
    if TIME.fullmatch(_clock_request(text)[0]):
        return matching_slots(text, candidates, today)
    return None


def time_only(text):
    text = normalize_slot_request(text)
    parts = text.rsplit(' ', 1)
    if parts[-1] in PERIODS and len(parts) == 2:
        text = parts[0]
    match = TIME.fullmatch(_clock_request(text)[0])
    return bool(match and (match['day'] or '') in ('', 'u'))



def is_slot_request(text, today):
    """Distinguish a new time request from confirmation/invalid replies."""
    if is_change_only(text):
        return True
    text = normalize_slot_request(text)
    if text in {'osvjezi', 'osvezi', 'osvjezi termine', 'osvezi termine'}:
        return True
    parts = text.rsplit(' ', 1)
    if parts[-1] in PERIODS:
        if len(parts) == 1:
            return True
        text = parts[0]
    if text in {'prvi slobodan termin', 'prvi slobodan', 'najraniji termin', 'sto ranije'}:
        return True
    if _day_filter(text, today) is not None:
        return True
    match = RANGE.fullmatch(text)
    if match:
        return (int(match['hour']) <= 23 and int(match['minute'] or 0) <= 59
                and (not match['day'] or _day_filter(match['day'], today) is not None))
    match = TIME.fullmatch(_clock_request(text)[0])
    if not match or int(match['hour']) > 23 or int(match['minute'] or 0) > 59:
        return False
    day = (match['day'] or '').strip()
    if day.endswith(' u'):
        day = day[:-2].strip()
    if day == 'u':
        return True
    if day:
        return _day_filter(day, today) is not None
    return bool(match['at'] or match['minute'] is not None or match['unit'])
