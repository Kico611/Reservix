"""Polish existing sandbox display data, without changing identifiers or bookings."""
import argparse
from uuid import UUID
from sqlalchemy import select, text
from models import Tenant, WhatsAppChannel, OutboundMessage
from repositories.postgres import ChannelRepository, ServiceRepository
from scripts.seed_sandbox import _assert_local_database, DISPLAY_NAMES

DESCRIPTIONS = {
    'Barber Studio': {
        'Šišanje': 'Klasično šišanje i oblikovanje',
        'Uređivanje brade': 'Oblikovanje i njega brade',
        'Šišanje i brada': 'Kompletno uređivanje kose i brade',
    },
    'Beauty Studio': {
        'Trajni lak': 'Uredni nokti i dugotrajan sjaj',
        'Gel nokti': 'Oblikovanje i nadogradnja gelom',
        'Pedikura': 'Njega stopala i noktiju',
    },
    'Hair Studio': {
        'Žensko šišanje': 'Šišanje i oblikovanje frizure',
        'Feniranje': 'Oblikovanje i stiliziranje kose',
        'Bojanje kose': 'Osvježenje boje i novi izgled',
    },
}


def polish_sandbox(session, *, channel_id, provider_channel_id, namespace='sandbox'):
    _assert_local_database(session)
    session.execute(text('SELECT pg_advisory_xact_lock(726310284513)')).scalar_one()
    channel = session.scalar(select(WhatsAppChannel).where(
        WhatsAppChannel.id == channel_id).with_for_update())
    if (channel is None or channel.provider != 'whapi'
            or channel.provider_channel_id != provider_channel_id
            or channel.name != f'Reservix {namespace} shared channel'
            or channel.channel_type != 'shared' or channel.status != 'active'
            or channel.credential_ref != 'env:RESERVIX_WHATSAPP_SANDBOX_SHARED'):
        raise ValueError('Not the expected shared sandbox channel')
    if session.scalar(select(OutboundMessage.id).where(
            OutboundMessage.channel_id == channel_id,
            OutboundMessage.status.in_(['pending', 'sending'])).limit(1)) is not None:
        raise ValueError('Outbox has pending/sending messages; inspect before renaming')
    salons = ChannelRepository(session).get_active_salons(channel_id)
    if len(salons) != len(DISPLAY_NAMES):
        raise ValueError('Unexpected sandbox salon count')
    plan = []
    for original, display in DISPLAY_NAMES.items():
        tenant_name = f'Reservix {namespace} shared {original}'
        matches = [salon for salon in salons if session.scalar(select(Tenant.name).where(
            Tenant.id == salon.tenant_id)) == tenant_name]
        if len(matches) != 1:
            raise ValueError('Unexpected sandbox tenant links')
        salon = matches[0]
        if salon.name not in {f'{original} [{namespace}-shared]', display}:
            raise ValueError('Unexpected salon name; refusing overwrite')
        services = ServiceRepository(session).list_by_salon(salon.tenant_id, salon.id)
        if len(services) != len(DESCRIPTIONS[original]) or {s.name for s in services} != set(DESCRIPTIONS[original]):
            raise ValueError('Unexpected service catalog; refusing overwrite')
        plan.append((salon, display, services, DESCRIPTIONS[original]))
    # Validate all scope before touching data. Existing custom descriptions are kept.
    result = []
    for salon, display, services, descriptions in plan:
        salon.name = display
        for service in services:
            if not service.description or not service.description.strip():
                service.description = descriptions[service.name]
        result.append(display)
    session.flush()
    return tuple(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--channel-id', type=UUID, required=True)
    parser.add_argument('--provider-channel-id', required=True)
    args = parser.parse_args()
    from core.database import SessionLocal, engine
    try:
        with SessionLocal.begin() as session:
            names = polish_sandbox(session, channel_id=args.channel_id,
                                   provider_channel_id=args.provider_channel_id)
        for name in names:
            print('Salon:', name)
        print('Updated display data. No bookings or WhatsApp messages changed.')
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
