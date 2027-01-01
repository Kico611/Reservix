"""Pure transition policy for the opt-in local dynamic Outbox pilot."""
import hashlib
import json


def channel_version(channel):
    fields = [str(channel.id), channel.status, channel.provider, channel.provider_channel_id,
              channel.phone_number, channel.credential_ref, channel.channel_type,
              channel.updated_at.isoformat()]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=True).encode()).hexdigest()


def transition_problem(current, desired, *, runtime_allowed, webhook_confirmed):
    if not runtime_allowed:
        return 'runtime_not_allowed'
    if current not in ('active', 'inactive') or desired not in ('active', 'inactive'):
        return 'unsupported_transition'
    if desired == 'active' and current != desired and webhook_confirmed != 'yes':
        return 'webhook_confirmation_required'
    return None
