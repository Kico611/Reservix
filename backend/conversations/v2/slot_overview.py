"""Compact, numbered availability overview in Croatian; no manual pages."""
from itertools import groupby
from messages.date_formatter import format_date

MAX_DAYS = 7
MAX_TEXT_UNITS = 4096
# Reserve space for notices prepended by the booking flow and repeated prompts.
OVERVIEW_BUDGET = 3800
DIGITS = tuple(f"{i}\ufe0f\u20e3" for i in range(10))


def units(text):
    return len(text.encode('utf-16-le')) // 2


def number_label(number):
    return ''.join(DIGITS[int(d)] for d in str(number)) if number <= 999999 else f'{number}.'


def compact(value):
    value = ' '.join(str(value).split())
    return value if len(value) <= 64 else value[:63] + '…'


def slot_time(slot):
    start = slot.local_start
    text = start.strftime('%H:%M')
    if start.utcoffset() != start.replace(fold=1-start.fold).utcoffset():
        text += f" UTC{start.strftime('%z')}"
    return text


def format_body(slots, first_number, *, plain_numbers=False):
    lines = []
    for day, day_entries in groupby(enumerate(slots, first_number), key=lambda p: p[1].local_start.date()):
        if lines:
            lines.append('')
        lines.append(f'*📌 {format_date(day)}*')
        for morning, entries in groupby(day_entries, key=lambda p: p[1].local_start.hour < 12):
            lines.append('☀️ Jutro:' if morning else '🌙 Popodne:')
            row = []
            for number, slot in entries:
                label = f'{number}.' if plain_numbers else number_label(number)
                row.append(f'{label} {slot_time(slot)}')
                if len(row) == 3:
                    lines.append(', '.join(row))
                    row = []
            if row:
                lines.append(', '.join(row))
    return '\n'.join(lines)


def first_available_days(slots):
    visible = []
    ordered = sorted(slots, key=lambda s: (s.local_start.date(), s.starts_at))
    for i, (_, day_slots) in enumerate(groupby(ordered, key=lambda s: s.local_start.date())):
        if i >= MAX_DAYS:
            break
        visible.extend(day_slots)
    return visible


def build_overview(slots, *, salon_name, employee_name, service_name, first_number, horizon_days):
    """Return exactly the visible offers and their single message.

    Prefer emoji numbering; compress numbers if necessary. A very dense
    schedule may exceed the message budget even then: keep complete days
    when possible, clearly label the truncation, and never save hidden offers.
    """
    candidates = first_available_days(slots)
    header = [f'🗓️ Slobodni termini u salonu *{compact(salon_name)}*',
              f'👤 Djelatnik: *{compact(employee_name)}*',
              f'✂️ Usluga: *{compact(service_name)}*']

    def render(visible, plain, truncated=False):
        lines = header.copy()
        if visible:
            lines += ['', format_body(visible, first_number, plain_numbers=plain), '',
                      '➡️ Pošaljite *broj termina* kojeg želite rezervirati.']
        else:
            lines += ['', f'U sljedećih {horizon_days} dana nema slobodnih termina.']
        if truncated:
            lines.append('ℹ️ Zbog duljine poruke prikazan je samo dio dostupnih termina.')
        lines += ['🔄 Za aktualnu ponudu pošaljite *osvježi*.',
                  '↩️ Za povratak pošaljite *0*.',
                  'ℹ️ Za otkazivanje pošaljite *otkaži*.']
        return '\n'.join(lines)

    text = render(candidates, False)
    if units(text) <= OVERVIEW_BUDGET:
        return candidates, text
    text = render(candidates, True)
    if units(text) <= OVERVIEW_BUDGET:
        return candidates, text
    # Whole days are preferred over cutting a date in half.
    boundaries = [i for i in range(1, len(candidates))
                  if candidates[i-1].local_start.date() != candidates[i].local_start.date()]
    for count in reversed(boundaries):
        text = render(candidates[:count], True, True)
        if units(text) <= OVERVIEW_BUDGET:
            return candidates[:count], text
    # An exceptionally dense single day: binary search the largest safe prefix.
    lo, hi = 1, boundaries[0] if boundaries else len(candidates)
    best = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        if units(render(candidates[:mid], True, True)) <= OVERVIEW_BUDGET:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    if not best:
        raise ValueError('Slot overview header exceeds message budget')
    visible = candidates[:best]
    return visible, render(visible, True, True)
