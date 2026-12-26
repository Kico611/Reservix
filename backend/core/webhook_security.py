"""Strict webhook JSON and PostgreSQL-compatible text validation."""
import json
import math


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Non-finite JSON number")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


def strict_json_loads(body):
    # RFC 8259: JSON exchanged between systems uses UTF-8. Never interpret
    # competing values for an event, identity or channel field.
    return json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object,
                      parse_constant=_reject_constant, parse_float=_finite_float)


def db_safe_text(value):
    # PostgreSQL text/JSONB reject NUL and unpaired Unicode surrogates.
    # Valid non-ASCII names, emoji, newlines and tabs remain supported.
    return (isinstance(value, str) and "\x00" not in value
            and not any(0xD800 <= ord(char) <= 0xDFFF for char in value))
