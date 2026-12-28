"""Password primitives for local accounts; never store raw passwords."""
from string import punctuation
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

# 64 MiB per hash. Bound login concurrency before exposing a login endpoint.
_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2,
                         hash_len=32, salt_len=16, type=Type.ID)
MIN_PASSWORD_LENGTH = 6
MAX_PASSWORD_BYTES = 1024


def _valid_input(password):
    if not isinstance(password, str):
        return False
    try:
        return 0 < len(password.encode("utf-8")) <= MAX_PASSWORD_BYTES
    except UnicodeError:
        return False


def hash_password(password: str) -> str:
    if not _valid_input(password) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError("Password must contain at least 6 characters and at most 1024 UTF-8 bytes")
    if not any(char in punctuation for char in password):
        raise ValueError("Password must contain at least one special character")
    return _HASHER.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not _valid_input(password) or not isinstance(password_hash, str):
        return False
    if not password_hash.startswith("$argon2id$") or len(password_hash) > 255:
        return False
    try:
        return _HASHER.verify(password_hash, password)
    except (VerificationError, InvalidHashError, ValueError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _HASHER.check_needs_rehash(password_hash)
