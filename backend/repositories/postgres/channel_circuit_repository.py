"""Caller owns the transaction; pause updates never shorten a stronger hold."""
from uuid import UUID
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from models.channel_circuit import ChannelCircuit
from repositories.postgres.channel_recovery_repository import ChannelRecoveryRepository
from integrations.whatsapp.v2.circuit_policy import pause_for_error


class ChannelCircuitRepository:
    def __init__(self, session: Session):
        self.session = session

    @staticmethod
    def blocked(channel_id):
        row = ChannelCircuit
        return or_(select(row.channel_id).where(
            row.channel_id == channel_id,
            or_(row.blocked_until.is_(None), row.blocked_until > func.clock_timestamp()),
        ).exists(), ChannelRecoveryRepository.blocked(channel_id))

    def is_blocked(self, channel_id: UUID) -> bool:
        return bool(self.session.scalar(select(self.blocked(channel_id))))

    def record_error(self, channel_id: UUID, code: str) -> bool:
        pause = pause_for_error(code)
        if pause is None:
            return False
        row = ChannelCircuit
        now = self.session.scalar(select(func.clock_timestamp()))
        until = None if pause.duration is None else now + pause.duration
        stmt = insert(row).values(channel_id=channel_id, blocked_until=until,
                                  reason=code, updated_at=now)
        # An indefinite hold wins. An existing longer timed hold also wins.
        stmt = stmt.on_conflict_do_update(index_elements=[row.channel_id],
            set_=dict(blocked_until=stmt.excluded.blocked_until,
                      reason=stmt.excluded.reason, updated_at=stmt.excluded.updated_at),
            where=(row.blocked_until.is_not(None) & or_(
                stmt.excluded.blocked_until.is_(None),
                stmt.excluded.blocked_until > row.blocked_until)))
        return self.session.execute(stmt.returning(row.channel_id)).scalar_one_or_none() is not None

    def clear(self, channel_id: UUID) -> bool:
        return self.session.execute(delete(ChannelCircuit).where(
            ChannelCircuit.channel_id == channel_id).returning(
            ChannelCircuit.channel_id)).scalar_one_or_none() is not None
