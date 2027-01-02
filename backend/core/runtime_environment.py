"""Explicit production boundary; sandbox helpers retain their local-only guards."""
import os
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import make_url

LOCAL_HOSTS = frozenset({'localhost', '127.0.0.1', '::1'})
PRODUCTION_DATABASE = 'reservix_prod'
PRODUCTION_HOST = 'postgres'
PRODUCTION_USER = 'reservix_app'
RUNTIME_FLAGS = (
    'RESERVIX_OUTBOX_ENABLED', 'RESERVIX_DYNAMIC_CHANNELS_ENABLED',
    'RESERVIX_HEALTH_SCHEDULER_ENABLED', 'RESERVIX_RECONCILIATION_ENABLED',
    'RESERVIX_REMINDERS_ENABLED', 'RESERVIX_MONITORING_ENABLED',
    'RESERVIX_MAINTENANCE_ENABLED', 'RESERVIX_AUTO_COMPLETE_ENABLED',
)


def is_production(env=None):
    env = os.environ if env is None else env
    mode = env.get('RESERVIX_ENV', 'development').strip().lower()
    if mode not in {'development', 'production'}:
        raise RuntimeError('RESERVIX_ENV must be development or production')
    return mode == 'production'


def flag(env, name):
    value = env.get(name, '0').strip().lower()
    if value not in {'0', '1', 'false', 'true'}:
        raise RuntimeError(f'Invalid boolean configuration: {name}')
    return value in {'1', 'true'}


def validate_database_url(value, env=None):
    """Before engine creation. Never include a DSN or credentials in errors."""
    env = os.environ if env is None else env
    production = is_production(env)
    if not production:
        # Preserve development/test configuration, but reserve the production name.
        try:
            url = make_url(value)
        except Exception:
            return
        if url.database == PRODUCTION_DATABASE:
            raise RuntimeError('Production database requires explicit production mode')
        return
    try:
        url = make_url(value)
    except Exception:
        raise RuntimeError('Invalid production database URL') from None
    if (env.get('RESERVIX_EXPECTED_DATABASE') != PRODUCTION_DATABASE
            or url.drivername != 'postgresql+psycopg' or url.host != PRODUCTION_HOST
            or url.database != PRODUCTION_DATABASE or url.username != PRODUCTION_USER
            or url.port not in {None, 5432} or url.query):
        raise RuntimeError('Production requires the isolated postgres/reservix_prod database and reservix_app role')
    password = url.password or ''
    if len(password) < 24 or password.upper().startswith(('REPLACE', 'CHANGE', 'PLACEHOLDER')):
        raise RuntimeError('Configure a strong production database password')


def validate_production_settings(url, env=None):
    env = os.environ if env is None else env
    if not is_production(env):
        return
    validate_database_url(url, env)
    if env.get('RUN_POSTGRES_TESTS') == '1':
        raise RuntimeError('Do not run PostgreSQL tests in production')
    if env.get('RESERVIX_AUTH_COOKIE_SECURE') != '1':
        raise RuntimeError('Production requires secure authentication cookies')
    origin = env.get('RESERVIX_AUTH_ORIGINS', '').strip()
    try:
        parsed = urlsplit(origin)
        valid = (parsed.scheme == 'https' and bool(parsed.hostname)
                 and '.' in parsed.hostname and parsed.hostname not in LOCAL_HOSTS
                 and not parsed.hostname.endswith(('.invalid', '.localhost'))
                 and parsed.port in (None, 443) and not parsed.username and not parsed.password
                 and not parsed.path and not parsed.query and not parsed.fragment
                 and ',' not in origin and '*' not in origin and not any(c.isspace() for c in origin))
    except ValueError:
        valid = False
    if not valid or env.get('CORS_ORIGINS', '').strip() != origin:
        raise RuntimeError('Configure one matching HTTPS auth and CORS origin')
    flags = {name: flag(env, name) for name in RUNTIME_FLAGS}
    armed = flag(env, 'RESERVIX_PRODUCTION_RUNTIME_ENABLED')
    if any(flags.values()) and not armed:
        raise RuntimeError('Production runtime is locked; schedulers must remain disabled until cutover')
    if env.get('RESERVIX_OUTBOX_CHANNEL_ID', '').strip():
        raise RuntimeError('Production does not support the single-channel sandbox runtime')
    outbox = flags['RESERVIX_OUTBOX_ENABLED']
    dynamic = flags['RESERVIX_DYNAMIC_CHANNELS_ENABLED']
    if outbox != dynamic:
        raise RuntimeError('Production sending requires the dynamic supervisor')
    if not outbox and any(flags[n] for n in ('RESERVIX_HEALTH_SCHEDULER_ENABLED',
            'RESERVIX_REMINDERS_ENABLED', 'RESERVIX_RECONCILIATION_ENABLED')):
        raise RuntimeError('Production channel schedulers require the dynamic supervisor')
    if outbox:
        if not flags['RESERVIX_HEALTH_SCHEDULER_ENABLED'] or not flags['RESERVIX_MONITORING_ENABLED']:
            raise RuntimeError('Production sending requires health and operational monitoring')
        try:
            ids = [UUID(part.strip()) for part in env.get('RESERVIX_OUTBOX_CHANNEL_IDS', '').split(',')]
        except ValueError:
            raise RuntimeError('Production requires explicit channel UUIDs') from None
        if not 1 <= len(ids) <= 100 or len(set(ids)) != len(ids):
            raise RuntimeError('Production requires a unique channel allowlist of at most 100 UUIDs')


def require_production_database(connection):
    """Verify server-side identity and deny elevated PostgreSQL application roles."""
    if connection.scalar(text('SELECT current_database()')) != PRODUCTION_DATABASE:
        raise RuntimeError('Unexpected production database')
    if connection.scalar(text('SELECT current_user')) != PRODUCTION_USER:
        raise RuntimeError('Unexpected production database role')
    elevated = connection.scalar(text('SELECT rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls FROM pg_roles WHERE rolname = current_user'))
    if elevated is not False:
        raise RuntimeError('Production application database role must not have elevated privileges')


def require_runtime_url(url):
    if is_production():
        validate_database_url(url)
        if not flag(os.environ, 'RESERVIX_PRODUCTION_RUNTIME_ENABLED'):
            raise RuntimeError('Production runtime is locked')
    elif (url.get_backend_name() != 'postgresql' or url.host not in LOCAL_HOSTS
          or url.database != 'reservix_dev'):
        raise RuntimeError('Development runtime requires local PostgreSQL reservix_dev')


def require_runtime_database(connection, url):
    require_runtime_url(url)
    if is_production():
        require_production_database(connection)
    elif connection.scalar(text('SELECT current_database()')) != 'reservix_dev':
        raise RuntimeError('Development runtime requires reservix_dev')
