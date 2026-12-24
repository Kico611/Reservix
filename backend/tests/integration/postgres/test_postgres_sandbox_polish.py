import os
import unittest
from uuid import uuid4, UUID


@unittest.skipUnless(os.getenv('RUN_POSTGRES_TESTS') == '1', 'PostgreSQL tests disabled')
class TestSandboxPolish(unittest.TestCase):
    def test_polish_is_scoped_and_idempotent(self):
        from core.database import SessionLocal
        from scripts.seed_sandbox import seed_sandbox
        from scripts.polish_sandbox import polish_sandbox
        from repositories.postgres import ChannelRepository, ServiceRepository
        token = uuid4().hex
        namespace = 'test-' + token[:20]
        provider = 'polish-' + token
        phone = '+38763' + str(int(token[:10], 16) % 1000000).zfill(6)
        with SessionLocal() as session:
            seed = seed_sandbox(session, mode='shared', provider_channel_id=provider,
                                phone_number=phone, namespace=namespace)
            channel_id = UUID(seed.channel_id)
            channels = ChannelRepository(session)
            services = ServiceRepository(session)
            def snapshot():
                return {s.id: (s.price, s.duration_minutes) for salon in channels.get_active_salons(channel_id)
                        for s in services.list_by_salon(salon.tenant_id, salon.id)}
            before = snapshot()
            with self.assertRaises(ValueError):
                polish_sandbox(session, channel_id=channel_id, provider_channel_id='wrong', namespace=namespace)
            args = dict(channel_id=channel_id, provider_channel_id=provider, namespace=namespace)
            names = polish_sandbox(session, **args)
            self.assertEqual(set(names), {'Barber Studio', 'Bella Nails', 'Studio Elegance'})
            self.assertEqual(names, polish_sandbox(session, **args))
            self.assertEqual(before, snapshot())
            for salon in channels.get_active_salons(channel_id):
                for service in services.list_by_salon(salon.tenant_id, salon.id):
                    self.assertTrue(service.description)
            again = seed_sandbox(session, mode='shared', provider_channel_id=provider,
                                 phone_number=phone, namespace=namespace)
            self.assertFalse(again.created)
            self.assertEqual(set(again.salon_names), set(names))
            session.rollback()
