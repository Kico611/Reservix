"""P3.7: negative HTTP security matrix for the LOCAL production-shaped stack only.
No real credentials, no authenticated mutations, no requests to external hosts.
"""
import argparse
import ast
import http.client
import json
from pathlib import Path
import re
import secrets
import sys
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent
HOST, PORT = '127.0.0.1', 8082
BAD_ORIGIN = 'https://p37-untrusted.invalid'
METHODS = {'get', 'post', 'put', 'patch', 'delete', 'head', 'options'}


def discover(root):
    """Read literal router declarations in the local checkout; fail on unknown forms."""
    routes = set()
    files = sorted((root / 'backend/api/admin').glob('*_router.py'))
    files += [root / 'backend/api/auth/router.py', root / 'backend/api/auth/account_router.py']
    if len(files) < 15:
        raise ValueError('Incomplete admin/auth router sources')
    for path in files:
        tree = ast.parse(path.read_text(encoding='utf-8-sig'), filename=str(path))
        prefixes = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'APIRouter':
                prefixes.append(next(ast.literal_eval(k.value) for k in node.keywords if k.arg == 'prefix'))
        if len(prefixes) != 1 or not isinstance(prefixes[0], str):
            raise ValueError(f'Unsupported router declaration: {path.name}')
        prefix = prefixes[0]
        if prefix not in ('/api/auth', '/api/admin') and not prefix.startswith('/api/superadmin'):
            raise ValueError(f'Unexpected prefix in {path.name}')
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
                        and isinstance(dec.func.value, ast.Name) and dec.func.value.id == 'router'):
                    continue
                method = dec.func.attr
                if method not in METHODS or method not in ('get', 'post', 'put', 'patch', 'delete'):
                    raise ValueError(f'Unreviewed route method: {method}')
                if not dec.args:
                    raise ValueError(f'Nonliteral route in {path.name}')
                route = prefix + ast.literal_eval(dec.args[0])
                entry = (method.upper(), route)
                if entry in routes:
                    raise ValueError(f'Duplicate route: {entry}')
                routes.add(entry)
    if len(routes) < 35 or ('GET', '/api/auth/me') not in routes:
        raise ValueError('Unexpectedly small API matrix')
    return sorted(routes)


def request_path(route, ids):
    path = re.sub(r'\{([A-Za-z_][A-Za-z0-9_]*)\}', lambda m: ids.setdefault(m[1], str(uuid4())), route)
    if '{' in path or '}' in path or not path.startswith('/api/'):
        raise ValueError(f'Unreviewed path: {route}')
    if path.startswith('/api/admin/'):
        params = {key: ids.setdefault(key, str(uuid4())) for key in ('tenant_id', 'salon_id', 'employee_id', 'service_id')}
        params['day'] = '2030-01-01'
        path += '?' + urlencode(params)
    return path


def configured_origin(root):
    # Read only the origin setting; never print or forward secrets from this file.
    values = []
    with (root / 'deploy/production.env').open(encoding='utf-8-sig') as stream:
        for line in stream:
            key, sep, value = line.strip().partition('=')
            if sep and key.strip() == 'RESERVIX_AUTH_ORIGINS':
                values.append(value.strip().strip('"\''))
    if len(values) != 1:
        raise ValueError('Expected exactly one RESERVIX_AUTH_ORIGINS in deploy/production.env')
    origin = values[0]
    parsed = urlsplit(origin)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.path
            or parsed.query or parsed.fragment or ',' in origin or '*' in origin or any(c.isspace() for c in origin)
            or origin == BAD_ORIGIN):
        raise ValueError('Expected a single HTTPS origin; check local production configuration')
    return origin


def fetch(method, path, headers=(), body=None):
    # HTTPConnection ignores proxy environment variables and does not follow redirects.
    connection = http.client.HTTPConnection(HOST, PORT, timeout=10)
    try:
        connection.putrequest(method, path)
        for key, value in headers:
            connection.putheader(key, value)
        if body is not None:
            connection.putheader('Content-Length', str(len(body)))
        connection.endheaders(body)
        response = connection.getresponse()
        data = response.read(65537)
        if len(data) > 65536:
            raise ValueError('Unexpectedly large response')
        return response.status, response.getheaders(), data
    finally:
        connection.close()


def verify(response, expected, detail=None):
    status, headers, body = response
    fields = {}
    for key, value in headers:
        fields.setdefault(key.lower(), []).append(value)
    if status != expected:
        return f'expected {expected}, received {status}'
    if expected != 404:  # API checks, not Nginx-generated webhook 404s
        cache = ','.join(fields.get('cache-control', [])).lower().split(',')
        directives = {v.strip() for v in cache}
        if 'no-store' not in directives or 'public' in directives:
            return 'missing private no-store policy'
    if 'set-cookie' in fields:
        return 'unexpected Set-Cookie on rejected request'
    if BAD_ORIGIN in fields.get('access-control-allow-origin', []) or '*' in fields.get('access-control-allow-origin', []):
        return 'unsafe CORS response'
    if detail is not None:
        try:
            data = json.loads(body)
        except (UnicodeError, ValueError):
            return 'expected JSON error'
        if data != {'detail': detail}:
            return 'unexpected error schema or detail (body intentionally not printed)'
    return None


def cases(routes, origin):
    ids = {}
    token = secrets.token_urlsafe(32)
    other = secrets.token_urlsafe(32)
    for method, route in routes:
        path = request_path(route, ids)
        if method == 'GET':
            for name, headers in [('anonymous', ()), ('unknown session', (('Cookie', 'reservix_session=' + token),)),
                                  ('ambiguous cookie', (('Cookie', f'reservix_session={token}; reservix_session={other}'),))]:
                yield f'{method} {route} [{name}]', method, path, headers, None, 401, 'Authentication required'
        else:
            json_header = (('Content-Type', 'application/json'),)
            for name, headers in [('missing Origin', json_header), ('foreign Origin', json_header + (('Origin', BAD_ORIGIN),)),
                                  ('duplicate Origin', json_header + (('Origin', origin), ('Origin', BAD_ORIGIN)))]:
                yield f'{method} {route} [{name}]', method, path, headers, b'{}', 403, 'Origin not allowed'
    good = (('Origin', origin), ('Content-Type', 'application/json'))
    for path, body, status, detail in [
        ('/api/auth/login', b'{"email":"a@example.invalid","email":"b@example.invalid","password":"synthetic!"}', 400, 'Invalid login request'),
        ('/api/auth/login', b' ' * 8193, 413, 'Request too large'),
        ('/api/auth/complete-setup', b'{"setup_token":"x","setup_token":"y","new_password":"synthetic!"}', 400, 'Invalid request'),
        ('/api/auth/complete-setup', b' ' * 8193, 413, 'Request too large'),
        ('/api/auth/change-password', b'{"current_password":"synthetic!","new_password":"synthetic2!"}', 401, 'Authentication required'),
        ('/api/auth/logout-all', b'', 401, 'Authentication required'),
        ('/api/auth/accounts', json.dumps({'email': 'p37@example.invalid', 'role': 'owner', 'tenant_id': str(uuid4())}).encode(), 401, 'Authentication required'),
        ('/api/auth/accounts/' + str(uuid4()) + '/reset-password', b'{}', 401, 'Authentication required'),
    ]:
        yield f'POST {path} [valid Origin, rejected input/session]', 'POST', path, good, body, status, detail
    yield 'POST login [unsupported media type]', 'POST', '/api/auth/login', (('Origin', origin), ('Content-Type', 'text/plain')), b'{}', 415, 'JSON required'
    yield 'GET /openapi.json [blocked]', 'GET', '/openapi.json', (), None, 404, None
    yield 'POST webhook [blocked before cutover]', 'POST', '/webhook/v2/' + str(uuid4()), (('Content-Type', 'application/json'),), b'{}', 404, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-test-stack', action='store_true', help='Confirm this is the isolated LOCAL v2 stack, not a tunnel to production.')
    args = parser.parse_args()
    if not args.local_test_stack:
        parser.error('Run only on the isolated local v2 stack with --local-test-stack')
    try:
        routes = discover(ROOT)
        origin = configured_origin(ROOT)
    except (OSError, ValueError, SyntaxError, StopIteration) as exc:
        print(f'Preflight failed: {type(exc).__name__}; check router sources and local config.', file=sys.stderr)
        return 1
    print(f'Discovered {len(routes)} declared auth/admin/superadmin routes. Target: {HOST}:{PORT}')
    passed = failed = 0
    for name, method, path, headers, body, expected, detail in cases(routes, origin):
        try:
            error = verify(fetch(method, path, headers, body), expected, detail)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            print(f'FAIL {name}: {type(exc).__name__}; stopping (no response body printed).', file=sys.stderr)
            return 1
        if error:
            print(f'FAIL {name}: {error}', file=sys.stderr)
            failed += 1
        else:
            print(f'PASS {expected} {name}')
            passed += 1
    print(f'P3.7 negative HTTP matrix: {passed}/{passed + failed} passed.')
    return int(failed != 0)


if __name__ == '__main__':
    raise SystemExit(main())
