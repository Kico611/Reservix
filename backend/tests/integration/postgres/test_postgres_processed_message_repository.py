import os
import unittest

from datetime import datetime
from uuid import uuid4


@unittest.skipUnless(
    os.getenv("RUN_POSTGRES_TESTS") == "1",
    "PostgreSQL integration tests are disabled"
)
class TestProcessedMessageRepository(unittest.TestCase):

    def setUp(self):

        from sqlalchemy import text

        from core.database import SessionLocal

        from repositories.postgres import (
            ChannelRepository,
            ProcessedMessageRepository,
        )

        self.session = SessionLocal()

        self.addCleanup(self.session.close)
        self.addCleanup(self.session.rollback)

        self.assertEqual(
            self.session.execute(
                text("SELECT current_database()")
            ).scalar_one(),
            "reservix_dev"
        )

        self.channel_repo = ChannelRepository(
            self.session
        )

        self.repository = ProcessedMessageRepository(
            self.session
        )

        self.channel_a = self.create_channel(
            "Channel A",
            "+38763000001"
        )

        self.channel_b = self.create_channel(
            "Channel B",
            "+38763000002"
        )

    def create_channel(
        self,
        name,
        phone_number
    ):

        return self.channel_repo.create(
            name=name,
            provider="whapi",
            provider_channel_id=(
                f"dedup-test-{uuid4()}"
            ),
            phone_number=phone_number,
            credential_ref="test-secret",
            channel_type="shared",
            status="active"
        )

    def test_claim_and_channel_isolation(self):

        from models import ProcessedWebhookMessage

        channel_id = self.channel_a.id
        message_id = "message-001"

        # Poruka jos nije obradjena
        self.assertFalse(
            self.repository.is_processed(
                channel_id,
                message_id
            )
        )

        # Prvi zahtjev preuzima obradu
        self.assertTrue(
            self.repository.claim(
                channel_id,
                message_id
            )
        )

        self.assertTrue(
            self.repository.is_processed(
                channel_id,
                message_id
            )
        )

        # Ponovljena dostava iste poruke
        self.assertFalse(
            self.repository.claim(
                channel_id,
                message_id
            )
        )

        # Isti ID na drugom kanalu
        self.assertTrue(
            self.repository.claim(
                self.channel_b.id,
                message_id
            )
        )

        # Druga poruka na istom kanalu
        self.assertTrue(
            self.repository.claim(
                channel_id,
                "message-002"
            )
        )

        # Provjera stvarnog zapisa
        stored = self.session.get(
            ProcessedWebhookMessage,
            (channel_id, message_id)
        )

        self.assertIsNotNone(stored)

        self.assertEqual(
            stored.provider_message_id,
            message_id
        )

        self.assertIsInstance(
            stored.processed_at,
            datetime
        )

        self.assertIsNotNone(
            stored.processed_at.utcoffset()
        )

    def test_rollback_allows_message_retry(self):

        channel_id = self.channel_a.id
        message_id = "rollback-message"

        # Simulacija neuspjesne obrade poruke
        with self.assertRaises(RuntimeError):

            with self.session.begin_nested():

                self.assertTrue(
                    self.repository.claim(
                        channel_id,
                        message_id
                    )
                )

                raise RuntimeError(
                    "Simulated processing failure"
                )

        # Evidencija poruke je ponistena
        self.assertFalse(
            self.repository.is_processed(
                channel_id,
                message_id
            )
        )

        # Ponovna dostava moze preuzeti obradu
        self.assertTrue(
            self.repository.claim(
                channel_id,
                message_id
            )
        )

        # Nakon uspjesne obrade duplikat se odbija
        self.assertFalse(
            self.repository.claim(
                channel_id,
                message_id
            )
        )

    def test_invalid_message_identifiers(self):

        invalid_ids = [
            None,
            123,
            "",
            "   ",
            "invalid message",
            "invalid\nmessage",
            "x" * 256
        ]

        for message_id in invalid_ids:

            with self.subTest(message_id=message_id):

                with self.assertRaises(ValueError):

                    self.repository.claim(
                        self.channel_a.id,
                        message_id
                    )

    def test_repository_does_not_commit(self):

        from core.database import SessionLocal

        from repositories.postgres import (
            ProcessedMessageRepository
        )

        channel_id = self.channel_a.id
        message_id = "uncommitted-message"

        self.assertTrue(
            self.repository.claim(
                channel_id,
                message_id
            )
        )

        # Druga transakcija ne vidi nespremljeni zapis
        with SessionLocal() as other_session:

            repository = ProcessedMessageRepository(
                other_session
            )

            self.assertFalse(
                repository.is_processed(
                    channel_id,
                    message_id
                )
            )

        self.session.rollback()

        # Evidencija nije trajno spremljena
        with SessionLocal() as other_session:

            repository = ProcessedMessageRepository(
                other_session
            )

            self.assertFalse(
                repository.is_processed(
                    channel_id,
                    message_id
                )
            )


if __name__ == "__main__":
    unittest.main()