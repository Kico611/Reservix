"""Inspect the configured local sandbox channel; --check performs one GET only."""
import argparse
import os
from uuid import UUID

import httpx
from sqlalchemy import text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Perform read-only Whapi health request")
    args = parser.parse_args()
    from core.database import SessionLocal, engine
    from models.whatsapp_channel import WhatsAppChannel
    from models.channel_circuit import ChannelCircuit
    from repositories.postgres.channel_circuit_repository import ChannelCircuitRepository
    from integrations.whatsapp.v2.credentials import EnvironmentCredentialResolver
    from integrations.whatsapp.v2.exceptions import CredentialError
    from integrations.whatsapp.v2.whapi_channel_health import check_whapi_health

    if engine.url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Local database required")
    try:
        channel_id = UUID(os.environ["RESERVIX_OUTBOX_CHANNEL_ID"])
    except (KeyError, ValueError):
        raise SystemExit("Sandbox channel ID missing or invalid") from None
    try:
        with SessionLocal() as session:
            if session.scalar(text("SELECT current_database()")) != "reservix_dev":
                raise SystemExit("Unexpected database")
            channel = session.get(WhatsAppChannel, channel_id)
            if channel is None or channel.provider != "whapi":
                raise SystemExit("Configured Whapi sandbox not found")
            provider_id = channel.provider_channel_id
            credential_ref = channel.credential_ref
            local_status = channel.status
            circuit = session.get(ChannelCircuit, channel_id)
            blocked = ChannelCircuitRepository(session).is_blocked(channel_id)
            print("Channel:", channel_id, "Local status:", local_status)
            print("Circuit:", "OPEN" if blocked else "CLOSED",
                  "Reason:", circuit.reason if circuit else None)
        # No connection or transaction held while talking to provider.
        if not args.check:
            print("Preview only. No provider request or DB writes.")
            return
        try:
            token = EnvironmentCredentialResolver().resolve(credential_ref)
        except CredentialError:
            print("Provider status: UNKNOWN Error: credential_unavailable")
            raise SystemExit(2) from None
        with httpx.Client(trust_env=False, follow_redirects=False) as client:
            result = check_whapi_health(client=client, token=token,
                                        expected_channel_id=provider_id)
        print("Provider status:", result.status.value, "HTTP:", result.http_status,
              "Error:", result.error_code)
        print("GET only. No messages sent, channel settings or DB records changed.")
        if result.error_code:
            raise SystemExit(2)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
