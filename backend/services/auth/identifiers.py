"""Canonical login identifier (ASCII email, case-insensitive)."""
import re


def normalize_email(email: str) -> str:
    if not isinstance(email, str):
        raise ValueError("Invalid email")
    email = email.strip().lower()
    if (not 1 <= len(email) <= 255 or not email.isascii()
            or not email.isprintable()
            or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)):
        raise ValueError("Invalid email")
    return email
