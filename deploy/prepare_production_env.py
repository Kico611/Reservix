"""Create isolated P2 credentials; never overwrite an existing environment."""
import argparse
import os
from pathlib import Path
import secrets
from urllib.parse import urlsplit


def prepare(root, origin):
    parsed = urlsplit(origin)
    if (parsed.scheme != 'https' or not parsed.hostname or '.' not in parsed.hostname
            or parsed.hostname in {'localhost', '127.0.0.1'}
            or parsed.hostname.endswith(('.invalid', '.localhost'))
            or parsed.port not in (None, 443) or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment or any(c.isspace() for c in origin)
            or ',' in origin or '*' in origin):
        raise ValueError('Use one HTTPS origin, without a trailing slash')
    if not (root / 'compose.production.yml').is_file():
        raise ValueError('Run from Reservix project root')
    app_file = root / 'deploy/production.env'
    db_file = root / 'deploy/secrets/postgres.env'
    if app_file.exists() or db_file.exists():
        raise ValueError('Credential file already exists; refusing overwrite')
    # Hex passwords are strong and safe in URL, env files and psql variables.
    admin = secrets.token_hex(32)
    app = secrets.token_hex(32)
    template = (root / 'deploy/production.env.example').read_text(encoding='utf-8')
    expected = {
        'RESERVIX_ENV': 'production', 'RESERVIX_EXPECTED_DATABASE': 'reservix_prod',
        'RESERVIX_AUTH_COOKIE_SECURE': '1', 'RESERVIX_PRODUCTION_RUNTIME_ENABLED': '0',
        **{f'RESERVIX_{name}_ENABLED': '0' for name in (
            'DYNAMIC_CHANNELS', 'OUTBOX', 'HEALTH_SCHEDULER', 'RECONCILIATION',
            'REMINDERS', 'MONITORING', 'MAINTENANCE', 'AUTO_COMPLETE')},
    }
    lines = [s for s in template.splitlines() if s and not s.lstrip().startswith('#')]
    values = dict(s.split('=', 1) for s in lines)
    if len(values) != len(lines) or any(values.get(k) != v for k,v in expected.items()):
        raise ValueError('Unexpected P1 template or enabled runtime; refusing generation')
    if any(k.startswith(('RESERVIX_WHATSAPP_', 'RESERVIX_WEBHOOK_SECRET_')) for k in values):
        raise ValueError('Provider credentials are not allowed in P2 template')
    if values.get('RESERVIX_OUTBOX_CHANNEL_ID') or values.get('RESERVIX_OUTBOX_CHANNEL_IDS'):
        raise ValueError('Channel scope must be empty before cutover')
    values.update(DATABASE_URL=f'postgresql+psycopg://reservix_app:{app}@postgres:5432/reservix_prod',
                  RESERVIX_AUTH_ORIGINS=origin, CORS_ORIGINS=origin)
    payloads = [(app_file, ''.join(f'{k}={v}\n' for k,v in values.items())),
                (db_file, f'POSTGRES_DB=reservix_prod\nPOSTGRES_USER=postgres\nPOSTGRES_PASSWORD={admin}\nRESERVIX_APP_DB_PASSWORD={app}\n')]
    db_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    created = []
    try:
        for path, content in payloads:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created.append(path)
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as out:
                out.write(content)
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    print('Created deploy/production.env and deploy/secrets/postgres.env (runtime locked).')
    print('Keep both files private. Do not reuse this rehearsal volume or credentials on the server.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True)
    args = parser.parse_args()
    try:
        prepare(Path.cwd(), args.origin)
    except (ValueError, OSError) as exc:
        raise SystemExit(f'Stopped: {exc}') from None
