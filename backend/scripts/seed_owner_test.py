"""Local-only empty salon and owner. Optional NEW dedicated sandbox channel."""
import argparse,re
from getpass import getpass
from sqlalchemy import select,text
from models import Tenant,WhatsAppChannel
from repositories.postgres import TenantRepository,SalonRepository,UserRepository,ChannelRepository
from scripts.seed_sandbox import _assert_local_database
from services.auth.passwords import hash_password
from services.auth.identifiers import normalize_email

NAME='Reservix Owner E2E (LOCAL)'
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--email',default='owner@reservix-e2e.test')
    p.add_argument('--provider-channel-id')
    p.add_argument('--phone-number')
    args=p.parse_args();email=normalize_email(args.email)
    if bool(args.provider_channel_id)!=bool(args.phone_number):p.error('Both channel ID and phone number are required together.')
    if args.provider_channel_id and (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}',args.provider_channel_id) or not re.fullmatch(r'\+[1-9][0-9]{1,14}',args.phone_number)):p.error('Invalid channel or E.164 phone')
    from core.database import SessionLocal,engine
    try:
        with SessionLocal() as s:_assert_local_database(s)
        password=getpass('New owner password: ')
        if password!=getpass('Repeat password: '):raise SystemExit('Passwords differ. Nothing changed.')
        hashed=hash_password(password);del password
        with SessionLocal.begin() as s:
            _assert_local_database(s);s.execute(text('SELECT pg_advisory_xact_lock(726310284515)'))
            users=UserRepository(s)
            if users.get_by_email(email) or s.scalar(select(Tenant.id).where(Tenant.name==NAME).limit(1)) is not None:raise SystemExit('Test owner or tenant already exists. Nothing changed.')
            if args.provider_channel_id and (ChannelRepository(s).get_by_provider_id('whapi',args.provider_channel_id) is not None or s.scalar(select(WhatsAppChannel.id).where((WhatsAppChannel.phone_number==args.phone_number)|(WhatsAppChannel.credential_ref=='env:RESERVIX_WHATSAPP_OWNER_E2E')).limit(1)) is not None):raise SystemExit('Channel or phone already exists; use a NEW test channel. Nothing changed.')
            tenant=TenantRepository(s).create(name=NAME)
            salon=SalonRepository(s).create(tenant_id=tenant.id,name='Moj testni salon',city='Čapljina',country='BA',currency='BAM',timezone='Europe/Sarajevo')
            user=users.create(email=email,full_name='Testni vlasnik');user.password_hash=hashed
            users.assign_membership(user_id=user.id,tenant_id=tenant.id,role='owner')
            channel_id=None
            if args.provider_channel_id:
                channels=ChannelRepository(s);channel=channels.create(name=NAME+' channel',provider='whapi',provider_channel_id=args.provider_channel_id,phone_number=args.phone_number,credential_ref='env:RESERVIX_WHATSAPP_OWNER_E2E',channel_type='dedicated',status='active')
                channels.link_salon(tenant_id=tenant.id,salon_id=salon.id,channel_id=channel.id);channel_id=channel.id
            tid,sid=tenant.id,salon.id
        print('Created empty local salon. No existing data changed.');print('Owner email:',email);print('Tenant:',tid);print('Salon:',sid)
        if channel_id:
            print('Channel UUID:',channel_id);print('Webhook path: /webhook/v2/'+str(channel_id));print('Credential reference: env:RESERVIX_WHATSAPP_OWNER_E2E');print('Configure only the NEW test channel before enabling workers. No provider calls made.')
        else:print('No WhatsApp channel connected; admin-only test until provisioned.')
    finally:engine.dispose()
if __name__=='__main__':main()
