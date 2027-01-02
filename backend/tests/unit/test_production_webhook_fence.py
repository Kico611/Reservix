"""No database or provider calls; tests production ingress policy and actual router."""
import os
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.webhook_v2 import create_webhook_v2_router
from core.webhook_runtime_policy import webhook_runtime_allows
from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator


class TestProductionWebhookFence(unittest.TestCase):
    def setUp(self):
        self.cid, self.other = uuid4(), uuid4()
        self.env = {'RESERVIX_ENV': 'production',
                    'RESERVIX_PRODUCTION_RUNTIME_ENABLED': '1',
                    'RESERVIX_OUTBOX_ENABLED': '1',
                    'RESERVIX_DYNAMIC_CHANNELS_ENABLED': '1',
                    'RESERVIX_OUTBOX_CHANNEL_IDS': str(self.cid)}
        self.secret = 'a' * 43
        auth = WebhookAuthenticator(environ={
            WebhookAuthenticator.variable_name(cid): self.secret for cid in (self.cid, self.other)})
        self.processor = Mock()
        self.processor.get_channel.return_value = None
        app = FastAPI()
        app.include_router(create_webhook_v2_router(processor=self.processor, authenticator=auth))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def post(self, cid, env, *, secret=True, payload=None):
        headers = {'X-Reservix-Webhook-Secret': self.secret} if secret else {}
        with patch.dict(os.environ, env, clear=True):
            return self.client.post(f'/webhook/v2/{cid}', headers=headers, json=payload or {})

    def assert_no_work(self):
        self.processor.get_channel.assert_not_called()
        self.processor.process_batch.assert_not_called()
        self.processor.process_status_batch.assert_not_called()

    def test_development_unchanged(self):
        self.assertTrue(webhook_runtime_allows(self.cid, {}))
        self.assertEqual(self.post(self.cid, {'RESERVIX_ENV':'development'}).status_code, 404)
        self.processor.get_channel.assert_called_once_with(self.cid)

    def test_locked_runtime_blocks_authenticated_messages(self):
        env = dict(self.env, RESERVIX_PRODUCTION_RUNTIME_ENABLED='0')
        response = self.post(self.cid, env, payload={'event':{'type':'messages','event':'post'}})
        self.assertEqual(response.status_code, 503)
        self.assert_no_work()

    def test_locked_runtime_blocks_status_callbacks(self):
        env = dict(self.env, RESERVIX_PRODUCTION_RUNTIME_ENABLED='0')
        response = self.post(self.cid, env, payload={'event':{'type':'statuses','event':'post'},'statuses':[]})
        self.assertEqual(response.status_code, 503)
        self.assert_no_work()

    def test_outbox_and_dynamic_must_both_be_enabled(self):
        for name in ('RESERVIX_OUTBOX_ENABLED','RESERVIX_DYNAMIC_CHANNELS_ENABLED'):
            with self.subTest(name=name):
                self.assertEqual(self.post(self.cid, dict(self.env, **{name:'0'})).status_code, 503)
        self.assert_no_work()

    def test_unlisted_channel_rejected_even_with_valid_secret(self):
        self.assertEqual(self.post(self.other, self.env).status_code, 503)
        self.assert_no_work()

    def test_allowlisted_channel_reaches_existing_channel_lookup(self):
        self.assertEqual(self.post(self.cid, self.env).status_code, 404)
        self.processor.get_channel.assert_called_once_with(self.cid)
        self.processor.process_batch.assert_not_called()

    def test_authentication_precedes_runtime_gate(self):
        env = dict(self.env, RESERVIX_PRODUCTION_RUNTIME_ENABLED='0')
        self.assertEqual(self.post(self.cid, env, secret=False).status_code, 401)
        self.assert_no_work()

    def test_invalid_configuration_fails_closed(self):
        for override in ({'RESERVIX_ENV':'invalid'}, {'RESERVIX_PRODUCTION_RUNTIME_ENABLED':'yes'},
                         {'RESERVIX_OUTBOX_CHANNEL_IDS':''}, {'RESERVIX_OUTBOX_CHANNEL_IDS':'bad'},
                         {'RESERVIX_OUTBOX_CHANNEL_IDS':f'{self.cid},{self.cid}'},
                         {'RESERVIX_OUTBOX_CHANNEL_IDS':','.join(map(str,[self.cid]+[uuid4() for _ in range(100)]))}):
            with self.subTest(override=override):
                env = dict(self.env, **override)
                self.assertFalse(webhook_runtime_allows(self.cid, env))
                self.assertEqual(self.post(self.cid, env).status_code, 503)
        self.assert_no_work()
