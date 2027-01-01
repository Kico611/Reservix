"""Read-only channel configuration diagnostics. No activation or outbound messages."""
import re
from threading import BoundedSemaphore
import httpx
from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
from integrations.whatsapp.v2.exceptions import CredentialError
from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator
from integrations.whatsapp.v2.whapi_channel_health import parse_health

CHECK_SLOTS = BoundedSemaphore(2)


def configuration(channel, peers, environ=None):
    resolver = EnvironmentCredentialResolver(environ)
    auth = WebhookAuthenticator(environ)
    try:
        token = resolver.resolve(channel.credential_ref)
    except CredentialError:
        token = None
    secret = auth.environ.get(auth.variable_name(channel.id))
    token_ok = token is not None
    secret_ok = auth.authenticate(channel.id, secret)
    independent = True
    for peer in peers:
        if peer.id == channel.id:
            continue
        try:
            other = resolver.resolve(peer.credential_ref)
        except CredentialError:
            other = None
        other_secret = auth.environ.get(auth.variable_name(peer.id))
        if (token_ok and token == other) or (secret_ok and secret == other_secret):
            independent = False
    return token, dict(token='ok' if token_ok else 'missing_or_invalid',
                       webhook_secret='ok' if secret_ok else 'missing_or_invalid',
                       independent_credentials='ok' if independent else 'duplicate',
                       provider_health='not_checked', channel_identity='not_checked',
                       phone_identity='not_checked')


def normalize_phone(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r'\+?([1-9][0-9]{1,14})(?:@s\.whatsapp\.net)?', value)
    return '+' + match.group(1) if match else None


def evaluate_health(payload, expected_id, expected_phone):
    result = dict(provider_health='invalid_response', channel_identity='not_confirmed', phone_identity='not_confirmed')
    observation = parse_health(payload, expected_channel_id=expected_id)
    if not isinstance(payload, dict):
        return result
    health = payload.get('health', payload)
    if not isinstance(health, dict):
        return result
    ids = [obj['channel_id'] for obj in (payload, health) if 'channel_id' in obj]
    if ids:
        result['channel_identity'] = 'ok' if all(i == expected_id for i in ids) else 'mismatch'
    result['provider_health'] = 'ok' if observation.authorized else (observation.error_code or observation.status.value)
    user = health.get('user')
    if isinstance(user, dict):
        phones = [p for p in (normalize_phone(user.get('phone')), normalize_phone(user.get('id'))) if p is not None]
        if phones:
            expected = normalize_phone(expected_phone)
            result['phone_identity'] = 'ok' if expected and all(p == expected for p in phones) else 'mismatch'
    return result


def probe(channel, peers, *, environ=None, client=None):
    token, result = configuration(channel, peers, environ)
    if channel.provider != 'whapi':
        result['provider_health'] = 'unsupported_provider'
    elif token and result['independent_credentials'] == 'ok':
        def check(http):
            try:
                response = http.get('https://gate.whapi.cloud/health', params={'wakeup':'false'},
                    headers={'Authorization':'Bearer '+token,'Accept':'application/json'}, timeout=10.0, follow_redirects=False)
                if response.status_code != 200:
                    return {'provider_health': f'health_http_{response.status_code}'}
                return evaluate_health(response.json(), channel.provider_channel_id, channel.phone_number)
            except httpx.RequestError:
                return {'provider_health':'health_network_error'}
            except ValueError:
                return {'provider_health':'invalid_response'}
        if client is not None:
            result.update(check(client))
        else:
            with httpx.Client(trust_env=False, follow_redirects=False) as http:
                result.update(check(http))
    return {'checks':result, 'configuration_verified':all(v == 'ok' for v in result.values()),
            'activation_available':False, 'webhook_delivery_verified':False, 'runtime_verified':False}
