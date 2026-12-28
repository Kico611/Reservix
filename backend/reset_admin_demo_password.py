"""Local-only reset of the two accounts created by seed_admin_demo.py.
Run from backend: python reset_admin_demo_password.py
"""
from getpass import getpass

TENANT_NAME = 'Reservix Admin Demo (LOCAL)'
ACCOUNTS = (
    ('owner@reservix-demo.test', 'owner'),
    ('employee@reservix-demo.test', 'employee'),
)


def main():
    from sqlalchemy import select, delete, text
    from core.database import SessionLocal, engine
    from models import Tenant, Membership, Salon, Employee, AuthSession, PasswordSetup
    from repositories.postgres import UserRepository
    from scripts.seed_sandbox import _assert_local_database
    from services.auth.passwords import hash_password

    url = engine.url
    if (url.get_backend_name() != 'postgresql' or url.database != 'reservix_dev'
            or url.host not in {'localhost', '127.0.0.1', '::1'}):
        raise SystemExit('Refused: local PostgreSQL reservix_dev required.')
    try:
        password = getpass('New demo password: ')
        if password != getpass('Repeat demo password: '):
            raise SystemExit('Passwords do not match. Nothing changed.')
        try:
            hashes = [hash_password(password) for _ in ACCOUNTS]
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        del password
        with SessionLocal.begin() as session:
            _assert_local_database(session)
            session.execute(text('SELECT pg_advisory_xact_lock(726310284514)')).scalar_one()
            tenants = session.scalars(select(Tenant).where(Tenant.name == TENANT_NAME)).all()
            if len(tenants) != 1 or tenants[0].status != 'active':
                raise SystemExit('Active demo tenant not found or ambiguous. Nothing changed.')
            tenant = tenants[0]
            repo = UserRepository(session)
            targets = []
            for (email, role), hashed in zip(ACCOUNTS, hashes):
                found = repo.get_by_email(email)
                user = repo.get_by_id(found.id, lock=True) if found else None
                if user is None or user.email != email or user.is_super_admin or not user.is_active:
                    raise SystemExit(f'Demo account missing or not eligible: {email}. Nothing changed.')
                memberships = session.scalars(select(Membership).where(Membership.user_id == user.id)).all()
                if len(memberships) != 1:
                    raise SystemExit(f'Unexpected membership count for {email}. Nothing changed.')
                membership = memberships[0]
                if (not membership.is_active or membership.role != role or membership.tenant_id != tenant.id):
                    raise SystemExit(f'Unexpected membership for {email}. Nothing changed.')
                if role == 'owner':
                    if membership.salon_id is not None or membership.employee_id is not None:
                        raise SystemExit('Unexpected owner scope. Nothing changed.')
                else:
                    salon = session.get(Salon, membership.salon_id) if membership.salon_id else None
                    employee = session.get(Employee, membership.employee_id) if membership.employee_id else None
                    if (salon is None or salon.tenant_id != tenant.id or not salon.is_active
                            or employee is None or employee.salon_id != salon.id or not employee.is_active):
                        raise SystemExit('Invalid demo employee scope. Nothing changed.')
                targets.append((user, hashed))
            for user, hashed in targets:
                user.password_hash = hashed
                session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
                session.execute(delete(PasswordSetup).where(PasswordSetup.user_id == user.id))
            session.flush()
        print('Demo passwords reset successfully. Existing demo sessions revoked.')
        for email, _ in ACCOUNTS:
            print('Login:', email)
        print('Use the new password you entered for both accounts. Other data unchanged.')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
