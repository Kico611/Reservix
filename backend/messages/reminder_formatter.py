"""Formatting only; never send or modify conversation state."""
from datetime import datetime
from zoneinfo import ZoneInfo
from messages.date_formatter import format_date


def _label(value: str) -> str:
    # Avoid accidental formatting/control lines from configurable names.
    value = ' '.join(value.split()).translate(str.maketrans('', '', '*_~`'))
    return value[:100] or '—'


def format_reminder(*, salon_name: str, service_name: str, employee_name: str,
                    starts_at: datetime, timezone_name: str) -> str:
    if starts_at.utcoffset() is None:
        raise ValueError('Timezone-aware appointment required')
    local = starts_at.astimezone(ZoneInfo(timezone_name))
    hour = local.strftime('%H:%M')
    if local.utcoffset() != local.replace(fold=1-local.fold).utcoffset():
        hour += f" UTC{local.strftime('%z')}"
    return (
        '🔔 *Podsjetnik na rezervaciju*\n\n'
        'Podsjećamo vas na nadolazeći termin. 😊\n\n'
        f'📍 Salon: *{_label(salon_name)}*\n'
        f'✂️ Usluga: *{_label(service_name)}*\n'
        f'👤 Djelatnik: *{_label(employee_name)}*\n'
        f'📅 Datum: *{format_date(local.date(), include_year=True)}*\n'
        f'🕒 Vrijeme: *{hour}*\n\n'
        'Veselimo se vašem dolasku!\n'
        'Za otkazivanje napišite *Otkaži*.'
    )
