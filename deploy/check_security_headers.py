"""Local P3.1 HTTP smoke test. No credentials or mutating API requests."""
from html.parser import HTMLParser
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlsplit

BASE = 'http://127.0.0.1:8082'
EXPECTED = {'X-Content-Type-Options':'nosniff', 'X-Frame-Options':'DENY',
            'Referrer-Policy':'no-referrer',
            'Permissions-Policy':'camera=(), microphone=(), geolocation=(), payment=(), usb=()'}
DIRECTIVES = {"script-src 'self'", "style-src 'self' 'unsafe-inline'", "connect-src 'self'",
              "worker-src 'self'", "frame-ancestors 'none'", "object-src 'none'",
              "base-uri 'none'", "form-action 'self'"}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Assets(HTMLParser):
    def __init__(self):
        super().__init__(); self.paths=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        p=a.get('src') if tag=='script' else a.get('href') if tag=='link' else None
        if p and p.startswith('/assets/') and not urlsplit(p).netloc:
            self.paths.append(p)

def check(path, status, cache=None, method='GET'):
    opener=build_opener(ProxyHandler({}), NoRedirect())
    try:
        response=opener.open(Request(BASE+path, method=method),timeout=10)
    except HTTPError as exc:
        response=exc
    with response:
        actual=response.status; h=response.headers; body=response.read()
    assert actual==status, f'{path}: expected {status}, got {actual}'
    for key,value in EXPECTED.items():
        assert h.get_all(key)==[value], f'{path}: missing/incorrect/duplicate {key}'
    policies=h.get_all('Content-Security-Policy') or []
    assert len(policies)==1, f'{path}: expected one CSP'
    directives={d.strip() for d in policies[0].split(';')}
    assert DIRECTIVES <= directives, f'{path}: incomplete CSP'
    assert 'unsafe-eval' not in policies[0], f'{path}: unsafe-eval in CSP'
    assert h.get('Strict-Transport-Security') is None, f'{path}: HSTS must be set on HTTPS proxy only'
    if cache:
        assert cache in (h.get('Cache-Control') or ''), f'{path}: wrong Cache-Control'
    if path=='/sw.js':
        assert h.get('Service-Worker-Allowed')=='/', 'Wrong service worker scope'
        assert 'javascript' in h.get('Content-Type',''), 'Wrong service worker MIME'
    print(f'PASS {actual} {path}')
    return body

def main():
    html=check('/',200,'no-store')
    check('/superadmin/dashboard',200,'no-store')
    check('/sw.js',200,'no-store')
    check('/manifest.json',200,'no-store')
    check('/offline.html',200,'no-store')
    check('/api/auth/me',401,'no-store')
    check('/health/live',200,'no-store')
    check('/health/ready',200,'no-store')
    check('/webhook/v2/00000000-0000-0000-0000-000000000001',404,method='POST')
    check('/openapi.json',404)
    check('/assets/reservix-nonexistent-check.js',404)
    parser=Assets(); parser.feed(html.decode('utf-8'))
    assert any(p.endswith('.js') for p in parser.paths), 'No built JavaScript asset found'
    for p in sorted(set(parser.paths)):
        check(p,200,'immutable')
    print('P3.1 HTTP checks passed. Browser CSP and actual TLS still require manual checks.')

if __name__=='__main__':
    main()
