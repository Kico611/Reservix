from datetime import datetime
from typing import Callable

from sqlalchemy.orm import Session
from core.platform_lifecycle_lock import lifecycle_shared

from conversations.v2.engine import ConversationEngine
from conversations.v2.states import ConversationState
from integrations.whatsapp.v2.contracts import ChannelConfig, IncomingMessage
from repositories.postgres.outbox_repository import OutboxRepository
from repositories.postgres.session_repository import SessionRepository
from services.postgres.booking.booking_service import utc_now


class ConversationMessageHandler:
    """Called inside the transaction owned by WebhookProcessor.

    Never sends HTTP requests and never commits independently.
    """

    def __init__(self, clock: Callable[[], datetime] = utc_now):
        self.clock = clock

    def __call__(
        self, session: Session, channel: ChannelConfig, message: IncomingMessage,
    ) -> None:
        lifecycle_shared(session, 'channel', channel.id)
        response = ConversationEngine(session, clock=self.clock).process(
            channel=channel, message=message,
        )

        # A confirmation menu has a unique textual code, not a numeric
        # fallback. Persist that fact for the future outbox worker.
        conversation = SessionRepository(session).get_active(
            channel_id=channel.id,
            sender_type=message.sender.identifier_type,
            sender=message.sender.identifier_value,
        )
        if conversation is None:
            raise RuntimeError("Conversation was not saved before enqueue")

        allow_numeric_selection = conversation.state not in {
            ConversationState.CONFIRM_BOOKING.value,
            ConversationState.CONFIRM_CANCELLATION.value,
            ConversationState.SELECT_APPOINTMENT.value,
        }

        OutboxRepository(session).enqueue(
            channel_id=channel.id,
            inbound_message_id=message.provider_message_id,
            recipient_type=message.sender.identifier_type,
            recipient_value=message.sender.identifier_value,
            text=response.text,
            options=[
                {"id": option.id, "title": option.title,
                 "description": option.description}
                for option in response.options
            ],
            allow_numeric_selection=allow_numeric_selection,
            short_lived=conversation.state in {
                ConversationState.SELECT_DATE.value,
                ConversationState.SELECT_APPOINTMENT.value,
                ConversationState.CONFIRM_BOOKING.value,
                ConversationState.CONFIRM_CANCELLATION.value,
            },
        )
