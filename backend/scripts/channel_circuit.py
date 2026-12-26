"""Inspect or explicitly clear the local sandbox circuit. Stop FastAPI before clearing."""
import argparse
import os
from uuid import UUID
from sqlalchemy import func, select, text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume", action="store_true", help="Clear hold after fixing cause")
    args = parser.parse_args()
    from core.database import SessionLocal, engine
    from models.channel_circuit import ChannelCircuit
    from models.whatsapp_channel import WhatsAppChannel
    from models.outbound_message import OutboundMessage
    from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
    from repositories.postgres.channel_recovery_repository import ChannelRecoveryRepository
    if engine.url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Local database required")
    channel_id = UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"])
    try:
        with SessionLocal.begin() as session:
            if session.scalar(text("SELECT current_database()")) != "reservix_dev":
                raise SystemExit("Unexpected database")
            channel = session.get(WhatsAppChannel, channel_id)
            if channel is None or channel.provider != "whapi":
                raise SystemExit("Sandbox channel not found")
            repo = ChannelCircuitRepository(session)
            row = session.get(ChannelCircuit, channel_id)
            print("Channel:", channel_id, "Channel status:", channel.status)
            print("Circuit:", "OPEN" if repo.is_blocked(channel_id) else "CLOSED",
                  "Reason:", row.reason if row else None,
                  "Until:", (row.blocked_until or "manual") if row else None)
            incident = ChannelRecoveryRepository(session).current(channel_id)
            if incident is not None:
                print("Health hold:", incident.reason, "Intervention:", incident.intervention_required,
                      "Success streak:", incident.success_streak)
            pending = session.scalar(select(func.count()).select_from(OutboundMessage).where(
                OutboundMessage.channel_id == channel_id, OutboundMessage.status == "pending"))
            print("Pending messages:", pending)
            if args.resume:
                if channel.status != "active":
                    raise SystemExit("Channel must be active before resuming")
                print("Sender/manual circuit cleared:", repo.clear(channel_id))
                print("Effective circuit remains open:", repo.is_blocked(channel_id))
            else:
                print("Preview only.")
            print("No WhatsApp request made. Outbox unchanged.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
