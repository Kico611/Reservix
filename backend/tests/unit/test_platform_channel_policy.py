import unittest
from uuid import UUID
from core.platform_channel_policy import validate_channel_draft, channel_setup_names


class TestPlatformChannelPolicy(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(validate_channel_draft('  Salon  test ', ' +12025550199 ', ' TEST-123 ', 'shared'),
                         ('Salon test', '+12025550199', 'TEST-123', 'shared'))

    def test_invalid_data(self):
        good = ['Test', '+12025550199', 'TEST-123', 'dedicated']
        for index, value in [(0, ''), (0, 'x\x00'), (0, 'x'*151), (1, '061111111'),
                             (1, '+0123'), (1, '+1234567890123456'), (2, 'a b'), (2, 'a/b'),
                             (2, ''), (3, 'active'), (3, None)]:
            args = good.copy(); args[index] = value
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                validate_channel_draft(*args)

    def test_config_names(self):
        uid = UUID('aabbccdd-1234-5678-90ab-abcdef012345')
        self.assertEqual(channel_setup_names(uid), {
            'token_env': 'RESERVIX_WHATSAPP_AABBCCDD1234567890ABABCDEF012345',
            'webhook_secret_env': 'RESERVIX_WEBHOOK_SECRET_AABBCCDD1234567890ABABCDEF012345',
            'webhook_path': '/webhook/v2/aabbccdd-1234-5678-90ab-abcdef012345'})
