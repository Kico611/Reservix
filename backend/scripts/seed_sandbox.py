"""Create an isolated Reservix sandbox fixture. Run from backend as a module."""
import argparse
import re
from dataclasses import dataclass
from datetime import time
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from models import Tenant, WhatsAppChannel
from repositories.postgres import (
    TenantRepository, SalonRepository, EmployeeRepository,
    ServiceRepository, ScheduleRepository, ChannelRepository,
)

# Each tuple contains (service name, base duration, base price).
# Employee 2 offers the first two services; the first has a custom price/duration.
DISPLAY_NAMES = {
    'Barber Studio': 'Barber Studio',
    'Beauty Studio': 'Bella Nails',
    'Hair Studio': 'Studio Elegance',
}

SALONS = (
    ("Barber Studio", "Mostar", ("Marko", "Ivan"), (
        ("Šišanje", 30, "20.00"), ("Uređivanje brade", 15, "10.00"),
        ("Šišanje i brada", 45, "28.00"),
    )),
    ("Beauty Studio", "Čapljina", ("Ana", "Petra"), (
        ("Trajni lak", 45, "30.00"), ("Gel nokti", 90, "55.00"),
        ("Pedikura", 60, "40.00"),
    )),
    ("Hair Studio", "Mostar", ("Marija", "Ivana"), (
        ("Žensko šišanje", 45, "30.00"), ("Feniranje", 30, "20.00"),
        ("Bojanje kose", 120, "80.00"),
    )),
)


@dataclass(frozen=True)
class SeedResult:
    channel_id: str
    provider_channel_id: str
    credential_ref: str
    mode: str
    salon_names: tuple[str, ...]
    created: bool


def _assert_local_database(session: Session) -> None:
    bind = session.get_bind()
    url = getattr(bind, "url", None)
    if url is None:
        url = bind.engine.url
    if (
        url.get_backend_name() != "postgresql"
        or url.host not in {"localhost", "127.0.0.1", "::1"}
        or url.database != "reservix_dev"
    ):
        raise RuntimeError("Seed requires local PostgreSQL reservix_dev")
    if session.execute(text("SELECT current_database()")).scalar_one() != "reservix_dev":
        raise RuntimeError("Unexpected database")


def seed_sandbox(session: Session, *, mode: str, provider_channel_id: str,
                 phone_number: str, namespace: str = "sandbox") -> SeedResult:
    """Caller owns the transaction. Never overwrite or delete existing data."""
    if mode not in {"shared", "dedicated"}:
        raise ValueError("Invalid sandbox mode")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", provider_channel_id):
        raise ValueError("Invalid provider channel ID")
    if not re.fullmatch(r"\+[1-9][0-9]{1,14}", phone_number):
        raise ValueError("Phone must use E.164 format")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", namespace):
        raise ValueError("Invalid sandbox namespace")
    _assert_local_database(session)
    # Serialize cooperating seed runs, including runs with different provider IDs.
    session.execute(text("SELECT pg_advisory_xact_lock(726310284513)")).scalar_one()

    fixtures = SALONS if mode == "shared" else SALONS[:1]
    prefix = f"Reservix {namespace} {mode}"
    channel_name = f"{prefix} channel"
    names = tuple(f"{name} [{namespace}-{mode}]" for name, *_ in fixtures)
    tenant_names = tuple(f"{prefix} {name}" for name, *_ in fixtures)
    credential_ref = f"env:RESERVIX_WHATSAPP_SANDBOX_{mode.upper()}"

    channels = ChannelRepository(session)
    named = session.scalars(select(WhatsAppChannel).where(
        WhatsAppChannel.name == channel_name,
    )).all()
    by_provider = channels.get_by_provider_id("whapi", provider_channel_id)

    if named or by_provider is not None:
        if len(named) != 1 or by_provider is None or named[0].id != by_provider.id:
            raise ValueError("Existing channel conflicts with this seed; no data changed")
        channel = named[0]
        if (channel.channel_type != mode or channel.phone_number != phone_number
                or channel.credential_ref != credential_ref or channel.status != "active"):
            raise ValueError("Existing sandbox channel configuration differs; no data changed")
        salons = channels.get_active_salons(channel.id)
        actual = []
        if len(salons) != len(fixtures):
            raise ValueError("Existing sandbox salon links differ; no data changed")
        for fixture, original_name, tenant_name in zip(fixtures, names, tenant_names):
            matched = [salon for salon in salons if session.scalar(select(Tenant.name).where(
                Tenant.id == salon.tenant_id)) == tenant_name]
            accepted = {original_name}
            if mode == "shared":
                accepted.add(DISPLAY_NAMES[fixture[0]])
            if len(matched) != 1 or matched[0].name not in accepted:
                raise ValueError("Existing sandbox salon links differ; no data changed")
            actual.append(matched[0].name)
        return SeedResult(str(channel.id), provider_channel_id, credential_ref, mode, tuple(actual), False)

    # Refuse partial fixtures or conflicting names instead of guessing ownership.
    if session.scalar(select(Tenant.id).where(Tenant.name.in_(tenant_names)).limit(1)) is not None:
        raise ValueError("Sandbox tenant already exists without its channel; inspect manually")
    if session.scalar(select(WhatsAppChannel.id).where(
        WhatsAppChannel.phone_number == phone_number,
    ).limit(1)) is not None:
        raise ValueError("Phone already belongs to a channel; no data changed")

    tenants = TenantRepository(session)
    salons = SalonRepository(session)
    employees = EmployeeRepository(session)
    services = ServiceRepository(session)
    schedules = ScheduleRepository(session)
    channel = channels.create(
        name=channel_name, provider="whapi", provider_channel_id=provider_channel_id,
        phone_number=phone_number, credential_ref=credential_ref,
        channel_type=mode, status="active",
    )
    for (base_name, city, staff, catalog), salon_name, tenant_name in zip(fixtures, names, tenant_names):
        tenant = tenants.create(name=tenant_name)
        salon = salons.create(tenant_id=tenant.id, name=salon_name, city=city,
                              country="BA", currency="BAM", timezone="Europe/Sarajevo")
        scope = {"tenant_id": tenant.id, "salon_id": salon.id}
        service_records = [services.create(**scope, name=name, duration_minutes=duration,
                                           price=Decimal(price))
                           for name, duration, price in catalog]
        for index, employee_name in enumerate(staff):
            employee = employees.create(**scope, name=employee_name)
            employee_scope = {**scope, "employee_id": employee.id}
            for service_index, service in enumerate(service_records):
                if index == 1 and service_index == 2:
                    continue
                custom = index == 1 and service_index == 0
                services.assign_to_employee(
                    **employee_scope, service_id=service.id,
                    custom_duration_minutes=service.duration_minutes + 15 if custom else None,
                    custom_price=service.price + Decimal("5.00") if custom else None,
                )
            for weekday in range(6):
                if weekday == 5:
                    intervals = [(time(9), time(13))] if index == 0 else []
                elif index == 0:
                    intervals = [(time(9), time(12)), (time(12, 30), time(17))]
                else:
                    intervals = [(time(10), time(14)), (time(14, 30), time(18))]
                if intervals:
                    schedules.replace_working_hours(**employee_scope, day_of_week=weekday,
                                                    intervals=intervals)
        channels.link_salon(**scope, channel_id=channel.id)
    return SeedResult(str(channel.id), provider_channel_id, credential_ref, mode, names, True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("shared", "dedicated"), required=True)
    parser.add_argument("--provider-channel-id", required=True)
    parser.add_argument("--phone-number", required=True)
    args = parser.parse_args()
    from core.database import SessionLocal, engine
    try:
        with SessionLocal.begin() as session:
            result = seed_sandbox(session, mode=args.mode,
                                  provider_channel_id=args.provider_channel_id,
                                  phone_number=args.phone_number)
        print("Created sandbox" if result.created else "Sandbox already exists (unchanged)")
        print(f"Channel UUID: {result.channel_id}")
        print(f"Provider channel ID: {result.provider_channel_id}")
        print(f"Credential reference: {result.credential_ref}")
        print(f"Webhook path: /webhook/v2/{result.channel_id}")
        print(f"RESERVIX_OUTBOX_CHANNEL_ID={result.channel_id}")
        for name in result.salon_names:
            print(f"Salon: {name}")
        print("No WhatsApp requests sent. Keep the outbox disabled until configured.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
