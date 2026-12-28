"""Targeted reconciliation using an exact channel and outbox ID.
No DB transaction remains open during the provider GET. No automatic resend.
"""
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
from integrations.whatsapp.v2.delivery_status import DeliveryStatus
from integrations.whatsapp.v2.whapi_message_lookup import MessageLookupError, WhapiMessageLookup
from integrations.whatsapp.v2.whapi_status_parser import valid_provider_id
from models.outbound_message import OutboundMessage
from models.whatsapp_channel import WhatsAppChannel
from repositories.postgres.delivery_receipt_repository import DeliveryReceiptRepository


@dataclass(frozen=True)
class LookupTarget:
    channel_id: UUID
    outbox_id: int
    provider_message_id: str
    provider_channel_id: str
    credential_ref: str
    outbox_status: str


@dataclass(frozen=True)
class ReconciliationResult:
    outbox_id: int
    provider_status: DeliveryStatus
    effective_status: DeliveryStatus | None
    inserted: bool


class DeliveryReconciliation:
    def __init__(self, *, session_factory, client, credential_resolver=None):
        self.session_factory = session_factory
        self.client = client
        self.resolver = credential_resolver or EnvironmentCredentialResolver()

    @staticmethod
    def _target(session, channel_id: UUID, outbox_id: int, *, lock=False) -> LookupTarget:
        stmt = select(OutboundMessage, WhatsAppChannel).join(
            WhatsAppChannel, WhatsAppChannel.id == OutboundMessage.channel_id,
        ).where(OutboundMessage.id == outbox_id, OutboundMessage.channel_id == channel_id)
        if lock:
            stmt = stmt.with_for_update(of=(OutboundMessage, WhatsAppChannel))
        pair = session.execute(stmt).one_or_none()
        if pair is None:
            raise MessageLookupError("outbox_not_found")
        row, channel = pair
        if channel.status != "active" or channel.provider.strip().lower() != "whapi":
            raise MessageLookupError("channel_unavailable")
        if row.status not in {"sent", "unknown"}:
            raise MessageLookupError("outbox_not_eligible")
        if not valid_provider_id(row.provider_outbound_message_id):
            raise MessageLookupError("no_provider_id")
        return LookupTarget(channel.id, row.id, row.provider_outbound_message_id,
                            channel.provider_channel_id, channel.credential_ref, row.status)

    def preview(self, *, channel_id: UUID, outbox_id: int):
        with self.session_factory() as session:
            target = self._target(session, channel_id, outbox_id)
            status = DeliveryReceiptRepository(session).get_status(
                channel_id=channel_id, provider_message_id=target.provider_message_id)
            return target.outbox_status, status

    def reconcile(self, *, channel_id: UUID, outbox_id: int) -> ReconciliationResult:
        with self.session_factory() as session:
            target = self._target(session, channel_id, outbox_id)
        token = self.resolver.resolve(target.credential_ref)
        observed = WhapiMessageLookup(client=self.client, token=token).get_status(
            target.provider_message_id)
        with self.session_factory.begin() as session:
            if self._target(session, channel_id, outbox_id, lock=True) != target:
                raise MessageLookupError("outbox_changed_during_lookup")
            repo = DeliveryReceiptRepository(session)
            scope = dict(channel_id=channel_id, provider_message_id=target.provider_message_id)
            inserted = repo.record(**scope, status=observed)
            effective = repo.get_status(**scope)
        return ReconciliationResult(outbox_id, observed, effective, inserted)
