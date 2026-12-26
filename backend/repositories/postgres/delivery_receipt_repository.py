from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from integrations.whatsapp.v2.delivery_status import DeliveryStatus, effective_delivery_status
from models.delivery_receipt import DeliveryReceipt
from models.outbound_message import OutboundMessage


class DeliveryReceiptRepository:
    """No HTTP or independent commits; caller owns the transaction."""

    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def _validate_message_id(value: str) -> None:
        if (not isinstance(value, str) or not 1 <= len(value) <= 255
                or not value.isprintable() or any(c.isspace() for c in value)):
            raise ValueError("Invalid provider message ID")

    def record(self, *, channel_id: UUID, provider_message_id: str,
               status: DeliveryStatus | str, occurred_at: datetime | None = None) -> bool:
        """Insert first evidence for a status; return False for a duplicate."""
        self._validate_message_id(provider_message_id)
        status = DeliveryStatus(status)
        if occurred_at is not None:
            if not isinstance(occurred_at, datetime) or occurred_at.utcoffset() is None:
                raise ValueError("Timezone-aware provider timestamp required")
            occurred_at = occurred_at.astimezone(timezone.utc)
        stmt = insert(DeliveryReceipt).values(
            channel_id=channel_id, provider_message_id=provider_message_id,
            status=status.value, occurred_at=occurred_at,
        ).on_conflict_do_nothing(index_elements=[
            "channel_id", "provider_message_id", "status",
        ]).returning(DeliveryReceipt.channel_id)
        return self.session.execute(stmt).scalar_one_or_none() is not None

    def list_receipts(self, *, channel_id: UUID, provider_message_id: str) -> list[DeliveryReceipt]:
        self._validate_message_id(provider_message_id)
        stmt = select(DeliveryReceipt).where(
            DeliveryReceipt.channel_id == channel_id,
            DeliveryReceipt.provider_message_id == provider_message_id,
        ).order_by(DeliveryReceipt.observed_at, DeliveryReceipt.status)
        return list(self.session.scalars(stmt))

    def get_status(self, *, channel_id: UUID, provider_message_id: str) -> DeliveryStatus | None:
        return effective_delivery_status(row.status for row in self.list_receipts(
            channel_id=channel_id, provider_message_id=provider_message_id,
        ))

    def get_outbox_status(self, *, channel_id: UUID, outbox_id: int) -> DeliveryStatus | None:
        """None means no linked delivery evidence, not a failed delivery."""
        provider_id = self.session.scalar(select(OutboundMessage.provider_outbound_message_id).where(
            OutboundMessage.channel_id == channel_id, OutboundMessage.id == outbox_id,
        ))
        if provider_id is None:
            return None
        return self.get_status(channel_id=channel_id, provider_message_id=provider_id)
