"""Conservative recipient resolution for original channel identities."""
import re

def resolve_recipient(identities) -> tuple[str, str] | None:
    """Fail closed for ambiguous or unsupported identities; never guess a phone."""
    unique = set(tuple(identity) for identity in identities)
    if len(unique) != 1:
        return None
    kind, value = next(iter(unique))
    if not isinstance(value, str):
        return None
    if kind == 'phone' and re.fullmatch(r'\+[1-9][0-9]{1,14}', value):
        return kind, value
    if kind == 'lid' and re.fullmatch(r'[0-9]{1,255}', value):
        return kind, value
    return None


