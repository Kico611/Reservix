import unittest
from unittest.mock import Mock
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.admin.calendar_router import create_calendar_router
from services.auth.authorization_service import AccessDenied, AuthenticationRequired
from services.postgres.booking.exceptions import BookingOfferChangedError


class TestCalendarEditRouter(unittest.TestCase):
    def setUp(self):
        self.service=Mock()
        self.app=FastAPI(); self.origin='http://localhost:3000'
        self.app.include_router(create_calendar_router(self.service,origins=(self.origin,)))
        self.client=TestClient(self.app)
        self.query={'tenant_id':str(uuid4()),'salon_id':str(uuid4())}
        self.appointment=str(uuid4())
        self.url=f'/api/admin/appointments/{self.appointment}/notes'
        self.data={'version':'2026-12-28T09:00:00+00:00','notes':'Demo'}

    def post(self, headers=None, data=None):
        return self.client.post(self.url,params=self.query,json=self.data if data is None else data,headers=headers or {})

    def test_origin_and_payload_validation(self):
        self.assertEqual(self.post().status_code,403)
        self.assertEqual(self.post({'Origin':self.origin},{**self.data,'role':'owner'}).status_code,400)
        self.service.edit_notes.assert_not_called()

    def test_authorization_and_conflicts(self):
        for error,status in [(AuthenticationRequired(),401),(AccessDenied(),403),(BookingOfferChangedError(),409)]:
            self.service.edit_notes.side_effect=error
            r=self.post({'Origin':self.origin})
            self.assertEqual(r.status_code,status)
            self.assertEqual(r.headers['cache-control'],'no-store')

    def test_note_response(self):
        self.service.edit_notes.return_value={'id':self.appointment,'status':'confirmed'}
        r=self.post({'Origin':self.origin})
        self.assertEqual(r.status_code,200); self.assertEqual(r.json()['id'],self.appointment)
        self.assertEqual(r.headers['cache-control'],'no-store')
        self.assertEqual(self.service.edit_notes.call_args.args[-2:],(self.data['version'],'Demo'))
