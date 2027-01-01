import unittest
from types import SimpleNamespace
from uuid import uuid4
import httpx
from core.platform_channel_check import probe, evaluate_health

class TestPlatformChannelCheck(unittest.TestCase):
    def setUp(self):
        self.c=SimpleNamespace(id=uuid4(),provider='whapi',provider_channel_id='TEST',phone_number='+12025550199',credential_ref='env:RESERVIX_WHATSAPP_TEST')
        self.env={'RESERVIX_WHATSAPP_TEST':'private-token','RESERVIX_WEBHOOK_SECRET_'+self.c.id.hex.upper():'x'*43}
        self.payload={'channel_id':'TEST','status':{'text':'AUTH'},'user':{'id':'12025550199@s.whatsapp.net'}}
    def test_verified_read_only(self):
        def handle(r):
            self.assertEqual(r.method,'GET'); self.assertEqual(r.url.host,'gate.whapi.cloud');self.assertEqual(r.url.params['wakeup'],'false');self.assertEqual(r.headers['Authorization'],'Bearer private-token')
            return httpx.Response(200,json=self.payload)
        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            result=probe(self.c,[],environ=self.env,client=client)
        self.assertTrue(result['configuration_verified']);self.assertFalse(result['activation_available']);self.assertNotIn('private-token',str(result))
    def test_missing_credentials_no_http(self):
        with httpx.Client(transport=httpx.MockTransport(lambda _:self.fail('Unexpected HTTP'))) as client:
            result=probe(self.c,[],environ={},client=client)
        self.assertFalse(result['configuration_verified']);self.assertEqual(result['checks']['token'],'missing_or_invalid')
    def test_duplicate_credentials_no_http(self):
        peer=SimpleNamespace(id=uuid4(),credential_ref=self.c.credential_ref)
        with httpx.Client(transport=httpx.MockTransport(lambda _:self.fail('Unexpected HTTP'))) as client:
            result=probe(self.c,[peer],environ=self.env,client=client)
        self.assertEqual(result['checks']['independent_credentials'],'duplicate')
    def test_missing_identity_and_mismatch(self):
        result=evaluate_health({'status':{'text':'AUTH'}},'TEST',self.c.phone_number)
        self.assertEqual(result['channel_identity'],'not_confirmed');self.assertEqual(result['phone_identity'],'not_confirmed')
        result=evaluate_health({**self.payload,'user':{'phone':'12025550198'}},'WRONG',self.c.phone_number)
        self.assertEqual(result['channel_identity'],'mismatch');self.assertEqual(result['phone_identity'],'mismatch')
    def test_non_authorized_and_http_error(self):
        self.assertNotEqual(evaluate_health({**self.payload,'status':{'text':'QR'}},'TEST',self.c.phone_number)['provider_health'],'ok')
        with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(401))) as client:
            result=probe(self.c,[],environ=self.env,client=client)
        self.assertEqual(result['checks']['provider_health'],'health_http_401')
