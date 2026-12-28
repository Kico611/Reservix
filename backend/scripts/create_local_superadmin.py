"""Explicit LOCAL-only bootstrap; no account promotion or password overwrite."""
from getpass import getpass


def main():
    from sqlalchemy import text
    from core.database import engine, SessionLocal
    from repositories.postgres.user_repository import UserRepository
    from services.auth.identifiers import normalize_email
    from services.auth.passwords import hash_password
    if (engine.url.get_backend_name() != "postgresql" or engine.url.database != "reservix_dev"
            or engine.url.host not in {"localhost", "127.0.0.1", "::1"}):
        raise SystemExit("Only local reservix_dev is allowed")
    email = normalize_email(input("New superadmin email: "))
    password = getpass("Password (at least 6 characters, including a special character): ")
    if password != getpass("Repeat password: "):
        raise SystemExit("Passwords do not match")
    hashed = hash_password(password)
    with SessionLocal.begin() as session:
        if session.scalar(text("SELECT current_database()")) != "reservix_dev":
            raise SystemExit("Wrong database")
        repo = UserRepository(session)
        if repo.get_by_email(email) is not None:
            raise SystemExit("Email already exists; existing accounts are not modified")
        user = repo.create(email=email, full_name="Superadmin")
        user.password_hash = hashed
        user.is_super_admin = True
    print("Local superadmin created.")


if __name__ == "__main__":
    main()
