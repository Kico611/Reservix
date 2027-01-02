"""Inbound production fence; independent of the reverse proxy and database."""
import os
from uuid import UUID

from core.runtime_environment import is_production, flag


def webhook_runtime_allows(channel_id: UUID, env=None) -> bool:
    env = os.environ if env is None else env
    try:
        if not is_production(env):
            return True  # Preserve the development/sandbox workflow.
        for name in ('RESERVIX_PRODUCTION_RUNTIME_ENABLED',
                     'RESERVIX_OUTBOX_ENABLED', 'RESERVIX_DYNAMIC_CHANNELS_ENABLED'):
            if not flag(env, name):
                return False
        ids = [UUID(part.strip()) for part in env.get('RESERVIX_OUTBOX_CHANNEL_IDS', '').split(',')]
        return 1 <= len(ids) <= 100 and len(set(ids)) == len(ids) and channel_id in ids
    except (ValueError, RuntimeError):
        return False  # Invalid configuration must never open production ingress.
