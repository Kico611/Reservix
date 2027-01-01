import unittest
from uuid import uuid4
from unittest.mock import Mock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.admin.platform_salons_router import create_platform_salons_router
from services.postgres.admin.platform_salons import LifecycleConflict
from services.auth.authorization_service import AccessDenied
from core.platform_lifecycle_lock import _key

class TestLifecycleRouter(unittest.TestCase):
    def setUp(self):
        self.service=Mock(); app=FastAPI(); app.include_router(create_platform_salons_router(self.service,origins=('https://example.test',)))
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.headers={'Origin':'https://example.test'};self.body={'status':'inactive','version':'v1'}
    def test_status_origin_auth_and_errors(self):
        for scope,method in [('salons',self.service.set_salon_status),('tenants',self.service.set_tenant_status)]:
            url=f'/api/superadmin/{scope}/{uuid4()}/status'
            self.assertEqual(self.client.post(url,json=self.body).status_code,403)
            method.assert_not_called()
            self.assertEqual(self.client.post(url,json={**self.body,'extra':'no'},headers=self.headers).status_code,400)
            method.assert_not_called()
            method.side_effect=AccessDenied();self.assertEqual(self.client.post(url,json=self.body,headers=self.headers).status_code,403)
            method.side_effect=LifecycleConflict('channel_outbox_busy');r=self.client.post(url,json=self.body,headers=self.headers)
            self.assertEqual(r.status_code,409);self.assertEqual(r.json()['detail'],'channel_outbox_busy');self.assertEqual(r.headers['cache-control'],'no-store')
            method.side_effect=None;method.return_value={'status':'inactive'};self.assertEqual(self.client.post(url,json=self.body,headers=self.headers).status_code,200)
    def test_lock_keys_are_stable_and_separated(self):
        ident=uuid4();self.assertEqual(_key('tenant',ident),_key('tenant',str(ident)))
        self.assertNotEqual(_key('tenant',ident),_key('channel',ident));self.assertNotEqual(_key('tenant',ident),_key('tenant',uuid4()))
