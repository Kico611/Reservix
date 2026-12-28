"""Inspect one sandbox message. Default: DB-only preview. --apply: GET + evidence."""
import argparse
import os
from uuid import UUID

import httpx
from sqlalchemy import text

from integrations.whatsapp.v2.exceptions import CredentialError
from integrations.whatsapp.v2.whapi_message_lookup import MessageLookupError
from services.postgres.messaging.delivery_reconciliation import DeliveryReconciliation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outbox-id", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.outbox_id <= 0:
        parser.error("Outbox ID must be positive")
    from core.database import SessionLocal, engine
    try:
        if engine.url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise MessageLookupError("local_database_required")
        with engine.connect() as connection:
            if connection.execute(text("SELECT current_database()")).scalar_one() != "reservix_dev":
                raise MessageLookupError("development_database_required")
        try:
            channel_id = UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"])
        except (KeyError, ValueError):
            raise MessageLookupError("sandbox_channel_not_configured") from None
        with httpx.Client(follow_redirects=False, trust_env=False) as client:
            service = DeliveryReconciliation(session_factory=SessionLocal, client=client)
            if not args.apply:
                outbox, delivery = service.preview(channel_id=channel_id, outbox_id=args.outbox_id)
                print(f"Outbox: {args.outbox_id} status: {outbox} delivery: {delivery}")
                print("Preview only. No provider request or DB writes.")
            else:
                result = service.reconcile(channel_id=channel_id, outbox_id=args.outbox_id)
                print(f"Outbox: {result.outbox_id} provider: {result.provider_status} "
                      f"effective: {result.effective_status} inserted: {result.inserted}")
                print("GET only. No WhatsApp message sent. Outbox unchanged.")
        return 0
    except MessageLookupError as exc:
        print(f"Lookup not completed: {exc}")
        return 1
    except CredentialError:
        print("Lookup not completed: channel credentials unavailable")
        return 1
    except Exception:
        print("Lookup not completed: database or unexpected error")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
