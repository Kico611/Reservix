"""Compact availability overview in Croatian; no manual pages."""
from itertools import groupby
from messages.date_formatter import format_date

MAX_DAYS = 7
MAX_TEXT_UNITS = 4096
# Reserve space for notices prepended by the booking flow and repeated prompts.
OVERVIEW_BUDGET = 3800


def units(text):
    return len(text.encode('utf-16-le')) // 2


def compact(value):
    value = ' '.join(str(value).split())
    return value if len(value) <= 64 else value[:63] + '…'


def slot_time(slot):
    start = slot.local_start
    text = start.strftime('%H:%M')
    if start.utcoffset() != start.replace(fold=1-start.fold).utcoffset():
        text += f" UTC{start.strftime('%z')}"
    return text


def format_body(slots):
    lines = []
    for day, day_entries in groupby(slots, key=lambda slot: slot.local_start.date()):
        if lines:
            lines.append('')
        lines.append(f'*📌 {format_date(day)}*')
        for morning, entries in groupby(day_entries, key=lambda slot: slot.local_start.hour < 12):
            lines.append('☀️ Jutro:' if morning else '🌙 Popodne:')
            row = []
            for slot in entries:
                row.append(f'*{slot_time(slot)}*')
                if len(row) == 4:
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


def build_overview(slots, *, salon_name, employee_name, service_name, horizon_days):
    """Return only the displayed offers, with a bounded message length."""
    candidates = first_available_days(slots)
    header = [f'🗓️ Slobodni termini u salonu *{compact(salon_name)}*',
              f'👤 Djelatnik: *{compact(employee_name)}*',
              f'✂️ Usluga: *{compact(service_name)}*']

    def render(visible, truncated=False):
        lines = header.copy()
        if visible:
            lines += ['', format_body(visible), '',
                      '➡️ Napišite dan i vrijeme termina, npr. *ponedjeljak u 9* ili *sutra u 15:30*. Možete napisati i *sutra popodne*.']
        else:
            lines += ['', f'U sljedećih {horizon_days} dana nema slobodnih termina.']
        if truncated:
            lines.append('ℹ️ Zbog duljine poruke prikazan je samo dio dostupnih termina.')
        lines += ['🔄 Za aktualnu ponudu pošaljite *osvježi*.',
                  '↩️ Za povratak napišite *Natrag*.',
                  'ℹ️ Za otkazivanje pošaljite *otkaži*.']
        return '\n'.join(lines)

    text = render(candidates)
    if units(text) <= OVERVIEW_BUDGET:
        return candidates, text
    # Whole days are preferred over cutting a date in half.
    boundaries = [i for i in range(1, len(candidates))
                  if candidates[i-1].local_start.date() != candidates[i].local_start.date()]
    for count in reversed(boundaries):
        text = render(candidates[:count], True)
        if units(text) <= OVERVIEW_BUDGET:
            return candidates[:count], text
    # An exceptionally dense single day: binary search the largest safe prefix.
    lo, hi = 1, boundaries[0] if boundaries else len(candidates)
    best = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        if units(render(candidates[:mid], True)) <= OVERVIEW_BUDGET:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    if not best:
        raise ValueError('Slot overview header exceeds message budget')
    visible = candidates[:best]
    return visible, render(visible, True)
