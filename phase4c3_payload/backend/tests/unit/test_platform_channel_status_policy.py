import unittest
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from uuid import uuid4
from core.platform_channel_status import channel_version, transition_problem


class TestPlatformChannelStatusPolicy(unittest.TestCase):
    def test_requires_live_runtime(self):
        for current, desired in [('active','inactive'),('inactive','active')]:
            self.assertEqual(transition_problem(current, desired, runtime_allowed=False,
                webhook_confirmed='yes'), 'runtime_not_allowed')

    def test_no_suspended_override(self):
        self.assertEqual(transition_problem('suspended','active', runtime_allowed=True,
            webhook_confirmed='yes'), 'unsupported_transition')

    def test_webhook_confirmation(self):
        self.assertEqual(transition_problem('inactive','active',runtime_allowed=True,
            webhook_confirmed='no'), 'webhook_confirmation_required')
        self.assertIsNone(transition_problem('inactive','active',runtime_allowed=True,
            webhook_confirmed='yes'))
        self.assertIsNone(transition_problem('active','inactive',runtime_allowed=True,
            webhook_confirmed='no'))

    def test_version_changes(self):
        c = SimpleNamespace(id=uuid4(),status='active',provider='whapi',provider_channel_id='A',
            phone_number='+12025550199',credential_ref='env:RESERVIX_WHATSAPP_TEST',
            channel_type='shared',updated_at=datetime.now(timezone.utc))
        original = channel_version(c)
        self.assertEqual(len(original),64)
        c.status='inactive'; self.assertNotEqual(channel_version(c),original)
        c.status='active'; c.updated_at += timedelta(seconds=1)
        self.assertNotEqual(channel_version(c),original)
