import os
import unittest
from datetime import datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo


@unittest.skipUnless(os.getenv("RUN_POSTGRES_TESTS") == "1", "PostgreSQL tests disabled")
class TestPostgresSeedSandbox(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import text
        from core.database import SessionLocal
        self.session = SessionLocal()
        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)
        self.assertEqual(self.session.execute(text("SELECT current_database()")).scalar_one(),
                         "reservix_dev")
        token = uuid4().hex
        self.namespace = "test-" + token[:20]
        self.provider_id = "seed-test-" + token
        self.phone = "+38763" + str(int(token[:10], 16) % 1000000).zfill(6)

    def seed(self, mode="shared", **overrides):
        from scripts.seed_sandbox import seed_sandbox
        args = dict(mode=mode, provider_channel_id=self.provider_id,
                    phone_number=self.phone, namespace=self.namespace)
        args.update(overrides)
        return seed_sandbox(self.session, **args)

    def salons(self, result):
        from uuid import UUID
        from repositories.postgres import ChannelRepository
        return ChannelRepository(self.session).get_active_salons(UUID(result.channel_id))

    def test_shared_fixture_and_custom_prices(self):
        from repositories.postgres import EmployeeRepository, ServiceRepository
        result = self.seed()
        self.assertTrue(result.created)
        salons = self.salons(result)
        self.assertEqual(len(salons), 3)
        self.assertEqual(len({salon.tenant_id for salon in salons}), 3)
        for salon in salons:
            scope = (salon.tenant_id, salon.id)
            staff = EmployeeRepository(self.session).list_by_salon(*scope)
            services = ServiceRepository(self.session)
            catalog = services.list_by_salon(*scope)
            self.assertEqual(len(staff), 2)
            self.assertEqual(len(catalog), 3)
            counts = sorted(len(services.list_employees_for_service(*scope, service.id))
                            for service in catalog)
            self.assertEqual(counts, [1, 2, 2])
            custom = [option for service in catalog
                      for option in services.list_employees_for_service(*scope, service.id)
                      if option.price == service.price + Decimal("5.00")
                      and option.duration_minutes == service.duration_minutes + 15]
            self.assertEqual(len(custom), 1)

    def test_repeat_seed_is_idempotent(self):
        from repositories.postgres import EmployeeRepository, ServiceRepository
        first = self.seed()
        ids = {salon.id for salon in self.salons(first)}
        second = self.seed()
        self.assertFalse(second.created)
        self.assertEqual(first.channel_id, second.channel_id)
        self.assertEqual(ids, {salon.id for salon in self.salons(second)})
        for salon in self.salons(second):
            scope = (salon.tenant_id, salon.id)
            self.assertEqual(len(EmployeeRepository(self.session).list_by_salon(*scope)), 2)
            self.assertEqual(len(ServiceRepository(self.session).list_by_salon(*scope)), 3)

    def test_dedicated_fixture_and_availability(self):
        from repositories.postgres import ServiceRepository, EmployeeRepository
        from services.postgres import BookingService
        result = self.seed("dedicated")
        salon, = self.salons(result)
        scope = (salon.tenant_id, salon.id)
        service = next(s for s in ServiceRepository(self.session).list_by_salon(*scope)
                       if s.name == "Šišanje")
        marko = next(e for e in EmployeeRepository(self.session).list_by_salon(*scope)
                     if e.name == "Marko")
        now = datetime(2027, 1, 18, 8, 0, tzinfo=ZoneInfo("Europe/Sarajevo"))
        availability = BookingService(self.session, clock=lambda: now).availability_service
        slots = availability.get_available_slots(
            tenant_id=salon.tenant_id, salon_id=salon.id, service_id=service.id,
            employee_id=marko.id, start_date=now.date(), now=now,
        )
        self.assertTrue(slots)
        self.assertEqual(slots[0].local_start.hour, 9)
        self.assertFalse(any(s.local_start.hour == 12 and s.local_start.minute < 30 for s in slots))

    def test_conflicting_configuration_is_rejected(self):
        first = self.seed()
        with self.assertRaises(ValueError):
            self.seed(provider_channel_id=self.provider_id + "-changed")
        with self.assertRaises(ValueError):
            self.seed(mode="dedicated")
        self.assertEqual(self.seed().channel_id, first.channel_id)
        self.assertEqual(len(self.salons(first)), 3)

    def test_invalid_inputs_are_rejected(self):
        for overrides in ({"mode": "invalid"}, {"phone_number": "123"},
                          {"provider_channel_id": ""}, {"namespace": "bad namespace"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                self.seed(**overrides)


if __name__ == "__main__":
    unittest.main()
