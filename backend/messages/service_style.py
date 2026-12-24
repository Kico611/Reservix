"""Presentation-only service descriptions; no selection or pricing logic."""
import unicodedata


def service_icon(name):
    value = ''.join(c for c in unicodedata.normalize('NFKD', name.casefold())
                    if not unicodedata.combining(c))
    if 'brad' in value and 'sisanj' in value:
        return '💈'
    if 'brad' in value:
        return '🪒'
    if any(word in value for word in ('nokt', 'lak', 'manikur')):
        return '💅'
    if 'pedikur' in value:
        return '🦶'
    if any(word in value for word in ('bojan', 'pramen', 'farban')):
        return '🎨'
    if 'fenir' in value:
        return '💨'
    if 'sisanj' in value:
        return '✂️'
    return '✨'


def service_description(name, description=None):
    icon = service_icon(name)
    label = ' '.join((description or '').split()) or 'Odaberite ovu uslugu'
    text = f'{icon} {label}'
    if len(text.encode('utf-16-le')) // 2 <= 72:
        return text
    while len(text.encode('utf-16-le')) // 2 > 71:
        text = text[:-1]
    return text.rstrip() + '…'
