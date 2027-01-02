"""Opt-in staging smoke test of edge limits; never sends credentials or POST requests."""
import argparse
import json
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit


def get(base, path, spoof=None):
    headers = {'Cache-Control': 'no-cache'}
    if spoof:
        headers['X-Forwarded-For'] = spoof
    try:
        response = urlopen(Request(base + path, headers=headers), timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        return response.status, response.headers, response.read(4096)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base-url', required=True)
    p.add_argument('--confirm-staging', action='store_true')
    a = p.parse_args()
    url = urlsplit(a.base_url)
    if not a.confirm_staging or url.scheme != 'https' or not url.hostname or url.username or url.password or url.path not in ('', '/') or url.query or url.fragment:
        p.error('Provide a dedicated HTTPS staging origin and --confirm-staging.')
    base = a.base_url.rstrip('/')
    status, h, _ = get(base, '/api/auth/login')
    if status != 405 or h.get('X-Reservix-Rate-Limited'):
        raise SystemExit(f'Expected initial GET login=405 on quiet staging; got {status}.')
    rejected = False
    for i in range(14):
        status, h, body = get(base, '/api/auth/login?edge_check=1', f'192.0.2.{i+1}')
        if status == 429 and h.get('X-Reservix-Rate-Limited') == 'edge':
            assert h.get('Cache-Control') == 'no-store'
            assert h.get('Retry-After') == '5'
            assert h.get('Strict-Transport-Security')
            assert json.loads(body)['detail']
            rejected = True
            break
        if status != 405:
            raise SystemExit(f'Unexpected login status {status}.')
    if not rejected:
        raise SystemExit('No edge rejection; check config, inherited real_ip settings and latency.')
    for path, expected in [('/',200),('/sw.js',200),('/api/auth/me',401),('/health/ready',404),('/webhook/v2/check',404)]:
        status, h, _ = get(base,path)
        if status != expected or h.get('X-Reservix-Rate-Limited'):
            raise SystemExit(f'FAIL {path}: {status}, expected {expected}')
        print(f'PASS {status} {path}')
    time.sleep(6)
    status,h,_ = get(base,'/api/auth/login')
    if status != 405 or h.get('X-Reservix-Rate-Limited'):
        raise SystemExit(f'FAIL auth recovery: {status}')
    print('PASS edge 429, spoofed XFF, independent routes and auth recovery.')

if __name__ == '__main__':
    main()
