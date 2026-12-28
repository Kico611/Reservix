"""Local sandbox health scheduler. Default: one due check; --watch runs continuously."""
import argparse
import asyncio
import logging
import os
from uuid import UUID
from sqlalchemy import text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    from core.database import SessionLocal, engine
    from services.postgres.runtime.health_scheduler import HealthScheduler
    from models.whatsapp_channel import WhatsAppChannel
    if engine.url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Local database required")
    try:
        channel_id = UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"])
    except (KeyError, ValueError):
        raise SystemExit("Sandbox channel ID missing or invalid") from None
    try:
        with SessionLocal() as session:
            if session.scalar(text("SELECT current_database()")) != "reservix_dev":
                raise SystemExit("Expected reservix_dev")
            channel = session.get(WhatsAppChannel, channel_id)
            if not HealthScheduler.eligible(channel):
                raise SystemExit("Active Whapi sandbox required")
            session.execute(text("SELECT 1 FROM channel_health_schedules LIMIT 1"))
        scheduler = HealthScheduler(session_factory=SessionLocal, channel_id=channel_id)
        if args.watch:
            logging.basicConfig(level=logging.INFO)
            print("Health scheduler running; Ctrl+C to stop.", flush=True)
            async def watch():
                stop = asyncio.Event()
                task = asyncio.create_task(scheduler.run_forever(stop))
                try:
                    await asyncio.shield(task)
                finally:
                    stop.set()
                    await task
            try:
                asyncio.run(watch())
            except KeyboardInterrupt:
                pass
        else:
            print("Observation saved" if scheduler.run_once() else "No due observation saved")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
