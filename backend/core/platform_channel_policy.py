"""Validation and secret *names* for newly provisioned inactive Whapi channels."""
import re
from uuid import UUID


def validate_channel_draft(name, phone_number, provider_channel_id, channel_type):
    if not all(isinstance(x, str) for x in (name, phone_number, provider_channel_id, channel_type)):
        raise ValueError('Invalid channel data')
    name = ' '.join(name.split())
    phone_number = phone_number.strip()
    provider_channel_id = provider_channel_id.strip()
    if not name or len(name) > 150 or not name.isprintable():
        raise ValueError('Invalid channel name')
    if not re.fullmatch(r'\+[1-9][0-9]{1,14}', phone_number):
        raise ValueError('Phone must be E.164')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,255}', provider_channel_id):
        raise ValueError('Invalid Whapi channel ID')
    if channel_type not in {'shared', 'dedicated'}:
        raise ValueError('Invalid channel type')
    return name, phone_number, provider_channel_id, channel_type


def channel_setup_names(channel_id):
    channel_id = UUID(str(channel_id))
    suffix = channel_id.hex.upper()
    return {'token_env': 'RESERVIX_WHATSAPP_' + suffix,
            'webhook_secret_env': 'RESERVIX_WEBHOOK_SECRET_' + suffix,
            'webhook_path': '/webhook/v2/' + str(channel_id)}
