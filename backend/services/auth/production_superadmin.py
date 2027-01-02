"""Operator-only CLI. No HTTP route, no startup hook, no password arguments."""
import argparse
import os
import sys
import warnings
from getpass import getpass, GetPassWarning


class Refused(Exception):
    pass


def _require_explicit_production():
    if os.environ.get('RESERVIX_ENV', '').strip().lower() != 'production':
        raise Refused('Explicit RESERVIX_ENV=production is required.')
    if os.environ.get('RUN_POSTGRES_TESTS') == '1':
        raise Refused('Test mode is not allowed.')


def _prompt(action):
    if not sys.stdin.isatty():
        raise Refused('An interactive terminal is required. Do not pipe credentials.')
    from services.auth.identifiers import normalize_email
    from services.auth.passwords import hash_password
    email = normalize_email(input('Superadmin email: '))
    hashed = None
    if action in ('create', 'reset-password'):
        print('Existing password rules apply. Use a long unique password for Superadmin.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            password = getpass('New password: ')
            repeat = getpass('Repeat new password: ')
        if password != repeat:
            raise Refused('Passwords do not match.')
        hashed = hash_password(password)
        del password, repeat
    phrase = {'create': 'CREATE', 'reset-password': 'RESET', 'revoke-sessions': 'REVOKE'}[action]
    if input(f'Type {phrase} to confirm {action} for {email}: ') != phrase:
        raise Refused('Cancelled; nothing changed.')
    return email, hashed


def _apply(session, action, email=None, hashed=None):
    """Transaction body. CLI caller verifies production and takes advisory lock."""
    from sqlalchemy import delete, func, select
    from models import User, AuthSession, PasswordSetup, PlatformEvent
    from repositories.postgres.user_repository import UserRepository
    repo = UserRepository(session)
    if action == 'status':
        total = session.scalar(select(func.count()).select_from(User).where(User.is_super_admin.is_(True)))
        active = session.scalar(select(func.count()).select_from(User).where(
            User.is_super_admin.is_(True), User.is_active.is_(True), User.password_hash.is_not(None)))
        return f'Superadmin accounts: {total}; active with password: {active}'
    if action not in ('create', 'reset-password', 'revoke-sessions'):
        raise Refused('Unknown operation.')
    if action in ('create', 'reset-password') and (not isinstance(hashed, str) or not hashed.startswith('$argon2id$')):
        raise Refused('A valid new password hash is required.')
    if action == 'create':
        if session.scalar(select(User.id).where(User.is_super_admin.is_(True)).limit(1)) is not None:
            raise Refused('A Superadmin already exists, including inactive accounts. Use recovery for an active account.')
        if repo.get_by_email(email) is not None:
            raise Refused('Email is already in use. Existing accounts are never promoted.')
        user = repo.create(email=email, full_name='Superadmin')
        user.is_super_admin = True
        user.password_hash = hashed
        event = 'cli_superadmin_created'
    else:
        user = session.scalar(select(User).where(User.email == email).with_for_update()
                              .execution_options(populate_existing=True))
        if user is None or not user.is_super_admin or not user.is_active:
            raise Refused('An existing active Superadmin is required. No account modified.')
        if repo.list_memberships(user.id, active_only=False):
            raise Refused('Superadmin has tenant memberships; review account manually before recovery.')
        if action == 'reset-password':
            user.password_hash = hashed
            event = 'cli_superadmin_password_reset'
        else:
            if user.password_hash is None:
                raise Refused('Account has no password; use reset-password.')
            event = 'cli_superadmin_sessions_revoked'
        session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
        session.execute(delete(PasswordSetup).where(PasswordSetup.user_id == user.id))
    # Existing schema requires actor_id; CLI has no authenticated web actor.
    # Use target as actor and distinct cli_* action to record provenance explicitly.
    session.add(PlatformEvent(actor_id=user.id, entity_type='user', entity_id=user.id, action=event))
    session.flush()
    return f'{event}: {user.id}'


def _run(action):
    _require_explicit_production()
    from sqlalchemy import text
    from core.config import get_database_url
    from core.runtime_environment import validate_production_settings, require_production_database
    from core.database import SessionLocal, engine
    validate_production_settings(get_database_url())
    # Preflight before prompting; close connection while hashing.
    with engine.connect() as connection:
        require_production_database(connection)
    email, hashed = (None, None) if action == 'status' else _prompt(action)
    with SessionLocal.begin() as session:
        require_production_database(session)
        if action != 'status':
            # Serialize all operator CLI writes across containers. Fail fast if busy.
            if session.scalar(text('SELECT pg_try_advisory_xact_lock(724816031, 3606)')) is not True:
                raise Refused('Another Superadmin CLI operation is running. Nothing changed.')
            session.execute(text("SET LOCAL lock_timeout = '5s'"))
        result = _apply(session, action, email, hashed)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['status', 'create', 'reset-password', 'revoke-sessions'])
    args = parser.parse_args(argv)
    try:
        print(_run(args.action))
    except (Refused, ValueError) as exc:
        # Only our own errors and password/identifier policy errors are expected here.
        # Do not print unknown ValueError contents (could contain a DSN).
        print(f'Refused: {exc}' if isinstance(exc, Refused) else 'Refused: invalid input or configuration.', file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt, GetPassWarning):
        print('Cancelled or secure password input unavailable.', file=sys.stderr)
        return 1
    except Exception:
        print('Operation failed; verify database, migrations and production settings. Check status before retrying.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
