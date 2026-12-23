from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from models import ProcessedWebhookMessage


class ProcessedMessageRepository:

    MAX_MESSAGE_ID_LENGTH = 255

    def __init__(self, session: Session):
        self.session = session

    @classmethod
    def _validate_message_id(
        cls,
        provider_message_id: str
    ):

        if not isinstance(provider_message_id, str):

            raise ValueError(
                "Invalid provider message ID"
            )

        if (
            not provider_message_id
            or len(provider_message_id)
            > cls.MAX_MESSAGE_ID_LENGTH
            or any(
                character.isspace()
                for character in provider_message_id
            )
            or not provider_message_id.isprintable()
        ):

            raise ValueError(
                "Invalid provider message ID"
            )

    def claim(
        self,
        channel_id: UUID,
        provider_message_id: str
    ) -> bool:

        self._validate_message_id(
            provider_message_id
        )

        stmt = (
            insert(ProcessedWebhookMessage)
            .values(
                channel_id=channel_id,
                provider_message_id=provider_message_id
            )
            .on_conflict_do_nothing(
                index_elements=[
                    "channel_id",
                    "provider_message_id"
                ]
            )
            .returning(
                ProcessedWebhookMessage.channel_id
            )
        )

        result = self.session.execute(
            stmt
        ).scalar_one_or_none()

        return result is not None

    def is_processed(
        self,
        channel_id: UUID,
        provider_message_id: str
    ) -> bool:

        self._validate_message_id(
            provider_message_id
        )

        stmt = select(
            ProcessedWebhookMessage.channel_id
        ).where(
            ProcessedWebhookMessage.channel_id
            == channel_id,
            ProcessedWebhookMessage.provider_message_id
            == provider_message_id
        )

        return bool(
            self.session.scalar(
                select(stmt.exists())
            )
        )