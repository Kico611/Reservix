"""Local synthetic Reservix benchmark. Never starts main/app lifespan or a real gateway.

Creates a NEW database per invocation using the local development role. Retains it
for EXPLAIN/inspection; never truncates, deletes or changes reservix_dev records.
"""
import argparse
import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time as timer
from uuid import uuid4
from zoneinfo import ZoneInfo

from scripts.load_policy import PROFILES, summarize


def validate_source(url, environ):
    if (url.get_backend_name() != 'postgresql' or url.host not in {'localhost','127.0.0.1','::1'}
            or url.database != 'reservix_dev' or url.query):
        raise RuntimeError('Benchmark requires a local reservix_dev URL without query overrides')
    if any(environ.get(key) for key in ('PGHOSTADDR', 'PGSERVICE', 'PGSERVICEFILE', 'PGOPTIONS')):
        raise RuntimeError('Unset PostgreSQL routing/options overrides before the benchmark')


def prepare_database():
    # Do not import core.database, models or services before setting DATABASE_URL.
    from core.config import get_database_url
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.pool import NullPool
    url = make_url(get_database_url())
    validate_source(url, os.environ)
    name = 'reservix_load_' + uuid4().hex[:12]
    db = create_engine(url, isolation_level='AUTOCOMMIT', poolclass=NullPool, hide_parameters=True)
    try:
        with db.connect() as conn:
            if conn.scalar(text('SELECT current_database()')) != 'reservix_dev':
                raise RuntimeError('Unexpected source database')
            # Generated, fixed-format identifier. No user-supplied SQL.
            conn.exec_driver_sql('CREATE DATABASE ' + db.dialect.identifier_preparer.quote(name) + ' TEMPLATE template0')
    finally:
        db.dispose()
    print(f'Created isolated database: {name}', flush=True)
    os.environ['DATABASE_URL'] = url.set(database=name).render_as_string(hide_password=False)
    # Only this process and migration subprocess use the new URL. No .env edits.
    result = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'],
                            cwd=Path(__file__).resolve().parents[1], env=os.environ.copy(),
                            capture_output=True, text=True, timeout=180)
    if result.returncode:
        # Do not print potentially sensitive driver diagnostics or connection URL.
        raise RuntimeError(f'Alembic failed (exit {result.returncode}); isolated database retained: {name}')
    return name


def create_fixtures(factory, n, prefix):
    from repositories.postgres import (TenantRepository, SalonRepository, EmployeeRepository,
        ServiceRepository, ScheduleRepository, ChannelRepository)
    from integrations.whatsapp.v2.contracts import ChannelConfig
    fixtures = []
    with factory.begin() as s:
        for i in range(n):
            token = f'{prefix}-{i}-{uuid4().hex[:8]}'
            tenant = TenantRepository(s).create(name=f'Load {token}')
            salon = SalonRepository(s).create(tenant_id=tenant.id, name=f'Salon {token}',
                city='Mostar', country='BA', currency='BAM', timezone='Europe/Sarajevo')
            employee = EmployeeRepository(s).create(tenant_id=tenant.id, salon_id=salon.id, name='Marko')
            services = ServiceRepository(s)
            service = services.create(tenant_id=tenant.id, salon_id=salon.id, name='Šišanje',
                duration_minutes=30, price=Decimal('20.00'))
            services.assign_to_employee(tenant_id=tenant.id, salon_id=salon.id,
                employee_id=employee.id, service_id=service.id)
            ScheduleRepository(s).replace_working_hours(tenant_id=tenant.id, salon_id=salon.id,
                employee_id=employee.id, day_of_week=0, intervals=[(time(9),time(16))])
            repo = ChannelRepository(s)
            channel = repo.create(name=f'Load {token}', provider='whapi', provider_channel_id=token,
                phone_number=f'+1555000{(0 if prefix=="web" else 100)+i:04d}', credential_ref='synthetic-not-a-token',
                channel_type='dedicated', status='active')
            repo.link_salon(tenant_id=tenant.id, salon_id=salon.id, channel_id=channel.id)
            config = ChannelConfig(id=channel.id, provider=channel.provider,
                provider_channel_id=channel.provider_channel_id, credential_ref=channel.credential_ref, status=channel.status)
            fixtures.append((tenant.id, salon.id, employee.id, service.id, config))
    return fixtures


def counts(factory, model, *where):
    from sqlalchemy import func, select
    with factory() as s:
        return s.scalar(select(func.count()).select_from(model).where(*where))


async def webhook_stage(factory, fixtures, profile):
    import httpx
    from fastapi import FastAPI
    from api.webhook_v2 import create_webhook_v2_router
    from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator
    from services.postgres.messaging.webhook_processor import WebhookProcessor
    from services.postgres.messaging.conversation_message_handler import ConversationMessageHandler
    from models import ProcessedWebhookMessage, OutboundMessage, ConversationSession
    now = datetime.now(timezone.utc).replace(microsecond=0)
    processor = WebhookProcessor(session_factory=factory,
        message_handler=ConversationMessageHandler(clock=lambda:now), clock=lambda:now)
    secrets = {f[4].id: uuid4().hex+uuid4().hex for f in fixtures}
    authenticator = WebhookAuthenticator({WebhookAuthenticator.variable_name(k):v for k,v in secrets.items()})
    app = FastAPI()
    app.include_router(create_webhook_v2_router(processor=processor, authenticator=authenticator))
    jobs = []
    for fixture in fixtures:
        channel = fixture[4]
        for i in range(profile.users_per_channel):
            payload = {'channel_id':channel.provider_channel_id,'event':{'type':'messages','event':'post'},
                'messages':[{'id':uuid4().hex,'from_me':False,'type':'text',
                    'chat_id':f'1555010{i:04d}@s.whatsapp.net','timestamp':int(now.timestamp()),'text':{'body':'Izbornik'}}]}
            jobs.append((channel.id,payload))
            if i%10 == 0:
                jobs.append((channel.id,payload))
    random.Random(2027).shuffle(jobs)
    limiter = asyncio.Semaphore(profile.concurrency)
    transport = httpx.ASGITransport(app=app,raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport,base_url='http://benchmark.invalid',trust_env=False) as client:
        async def run(job):
            cid,payload=job
            async with limiter:
                started=timer.perf_counter()
                try:
                    response=await client.post(f'/webhook/v2/{cid}',json=payload,
                        headers={'X-Reservix-Webhook-Secret':secrets[cid]})
                    outcome=f'http_{response.status_code}'
                    processed=duplicates=ignored=0
                    if response.status_code==200:
                        data=response.json()
                        processed,duplicates,ignored=(data[k] for k in ('processed','duplicates','ignored'))
                    return (outcome,(timer.perf_counter()-started)*1000,processed,duplicates,ignored,
                            (cid,payload['messages'][0]['id']))
                except Exception as exc:
                    return ('error_'+type(exc).__name__,(timer.perf_counter()-started)*1000,0,0,0,None)
        started=timer.perf_counter()
        results=await asyncio.gather(*(run(job) for job in jobs))
        wall=timer.perf_counter()-started
    ids=[f[4].id for f in fixtures]
    accepted={r[5] for r in results if r[0]=='http_200'}
    processed=sum(r[2] for r in results)
    duplicates=sum(r[3] for r in results)
    ignored=sum(r[4] for r in results)
    report=summarize([(r[0],r[1]) for r in results],wall)
    report.update(unique_accepted=len(accepted),processed=processed,duplicates=duplicates,ignored=ignored,
        db_processed=counts(factory,ProcessedWebhookMessage,ProcessedWebhookMessage.channel_id.in_(ids)),
        db_outbox=counts(factory,OutboundMessage,OutboundMessage.channel_id.in_(ids)),
        db_sessions=counts(factory,ConversationSession,ConversationSession.channel_id.in_(ids)))
    allowed={'http_200','http_429'} if profile.users_per_channel>=300 else {'http_200'}
    report['passed']=(set(report['outcomes'])<=allowed and bool(accepted) and ignored==0
        and processed==len(accepted)==report['db_processed']==report['db_outbox']==report['db_sessions']
        and processed+duplicates==report['outcomes'].get('http_200',0))
    return report


def booking_stage(factory,fixtures,profile):
    from services.postgres import CustomerService, SlotUnavailableError
    from models import Appointment, Customer, CustomerIdentity
    now=datetime(2027,1,18,8,45,tzinfo=ZoneInfo('Europe/Sarajevo'))
    jobs=[]
    for tenant,salon,employee,service,channel in fixtures:
        with factory() as s:
            customer=CustomerService(s,clock=lambda:now)
            slots=customer.booking_service.availability_service.get_available_slots(tenant_id=tenant,
                salon_id=salon,employee_id=employee,service_id=service,start_date=now.date(),now=now)
            slot=next(slot for slot in slots if slot.local_start.hour==9 and slot.local_start.minute==0)
        for i in range(profile.booking_contenders):
            jobs.append((tenant,salon,channel.id,slot,f'+1555020{i:04d}'))
    # Round-robin interleaving preserves contention while testing channel isolation.
    jobs=[jobs[j*profile.booking_contenders+i] for i in range(profile.booking_contenders) for j in range(len(fixtures))]
    def run(job):
        tenant,salon,cid,slot,sender=job
        started=timer.perf_counter()
        try:
            with factory.begin() as s:
                CustomerService(s,clock=lambda:now).book_for_sender(tenant_id=tenant,salon_id=salon,
                    channel_id=cid,sender_type='phone',sender=sender,expected_slot=slot,full_name='Synthetic Customer')
            outcome='confirmed'
        except SlotUnavailableError:
            outcome='slot_unavailable'
        except Exception as exc:
            outcome='error_'+type(exc).__name__
        return outcome,(timer.perf_counter()-started)*1000
    started=timer.perf_counter()
    with ThreadPoolExecutor(max_workers=profile.concurrency) as executor:
        results=list(executor.map(run,jobs))
    report=summarize(results,timer.perf_counter()-started)
    from sqlalchemy import select,func
    tenants=[f[0] for f in fixtures]; salons=[f[1] for f in fixtures]
    with factory() as s:
        per_salon=dict(s.execute(select(Appointment.salon_id,func.count()).where(
            Appointment.salon_id.in_(salons),Appointment.status=='confirmed').group_by(Appointment.salon_id)).all())
    report.update(confirmed_per_salon=sorted(per_salon.values()),
        db_appointments=counts(factory,Appointment,Appointment.salon_id.in_(salons)),
        db_customers=counts(factory,Customer,Customer.tenant_id.in_(tenants)),
        db_identities=counts(factory,CustomerIdentity,CustomerIdentity.tenant_id.in_(tenants)))
    n=len(fixtures)
    report['passed']=(report['outcomes']=={'confirmed':n,'slot_unavailable':n*(profile.booking_contenders-1)}
        and len(per_salon)==n and all(v==1 for v in per_salon.values())
        and report['db_appointments']==report['db_customers']==report['db_identities']==n)
    return report


async def outbox_stage(factory,fixtures,profile):
    from sqlalchemy import select,func
    from models import OutboundMessage,DeliveryReceipt
    from integrations.whatsapp.v2.contracts import SendResult
    from repositories.postgres.outbox_repository import OutboxRepository
    from services.postgres.runtime.outbox_worker import OutboxWorker
    from services.postgres.runtime.multi_channel_runtime import ChannelJob,run_group
    ids=[f[4].id for f in fixtures]
    with factory.begin() as s:
        repo=OutboxRepository(s)
        for cid in ids:
            for i in range(profile.outbox_per_channel):
                repo.enqueue(channel_id=cid,inbound_message_id=uuid4().hex,recipient_type='phone',
                             recipient_value=f'+1555030{i:04d}',text='Synthetic message')
    sent=Counter()
    class FakeGateway:
        async def send_text(self,*,channel,recipient,text):
            await asyncio.sleep(.005)
            sent[channel.id]+=1
            return SendResult(channel.id,uuid4().hex,'sent')
        async def send_menu(self,**kwargs):
            raise AssertionError('Unexpected menu in synthetic text-only queue')
    gateway=FakeGateway()
    samples=[]; errors=Counter()
    def tick(worker):
        async def run():
            started=timer.perf_counter()
            try:
                worked=await worker.run_once()
                if worked: samples.append(('worked',(timer.perf_counter()-started)*1000))
                return worked
            except Exception as exc:
                errors[type(exc).__name__]+=1
                raise
        return run
    def snapshot():
        with factory() as s:
            return dict(s.execute(select(OutboundMessage.status,func.count()).where(
                OutboundMessage.channel_id.in_(ids)).group_by(OutboundMessage.status)).all())
    stop=asyncio.Event()
    jobs=[ChannelJob(cid,'outbox',tick(OutboxWorker(session_factory=factory,gateway=gateway,channel_id=cid,
            retry_http_429=False)),.25,drain=True) for cid in ids]
    started=timer.perf_counter()
    task=asyncio.create_task(run_group(jobs,stop,asyncio.Semaphore(min(8,profile.concurrency))))
    timed_out=False
    try:
        while True:
            state=await asyncio.to_thread(snapshot)
            if not (state.get('pending',0)+state.get('sending',0)):
                break
            if task.done():
                await task
                raise RuntimeError('Outbox job group terminated unexpectedly')
            if timer.perf_counter()-started>=profile.drain_seconds:
                timed_out=True
                break
            await asyncio.sleep(.5)
    finally:
        stop.set()
        await task
    wall=timer.perf_counter()-started
    state=await asyncio.to_thread(snapshot)
    n=len(ids)*profile.outbox_per_channel
    report={'queued':n,'status_counts':state,'fake_gateway_calls':sum(sent.values()),
        'sent_per_channel':sorted(sent.get(cid,0) for cid in ids),'timed_out':timed_out,'worker_errors':dict(errors),
        'wall_seconds':round(wall,3),'sent_per_second':round(state.get('sent',0)/wall,2),
        'worker_ticks':summarize(samples,wall),
        'accepted_receipts':counts(factory,DeliveryReceipt,DeliveryReceipt.channel_id.in_(ids),DeliveryReceipt.status=='accepted'),
        'sent_receipts':counts(factory,DeliveryReceipt,DeliveryReceipt.channel_id.in_(ids),DeliveryReceipt.status=='sent'),
        'sent_with_one_attempt':counts(factory,OutboundMessage,OutboundMessage.channel_id.in_(ids),
                                       OutboundMessage.status=='sent',OutboundMessage.attempts==1)}
    report['passed']=(not timed_out and not errors and state=={'sent':n} and sum(sent.values())==n
        and sorted(sent.values())==[profile.outbox_per_channel]*len(ids)
        and report['accepted_receipts']==report['sent_receipts']==report['sent_with_one_attempt']==n)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=PROFILES,default='smoke')
    parser.add_argument('--report',type=Path,help='Optional new JSON file; never overwrites a file')
    args=parser.parse_args()
    if args.report and args.report.exists(): parser.error('Report already exists')
    profile=PROFILES[args.profile]
    name=None
    engine=None
    report={'profile':args.profile,'configuration':vars(profile),'stages':{}}
    try:
        name=prepare_database()
        report['database']=name
        from sqlalchemy import event,text
        from core.database import engine,SessionLocal
        import models
        if engine.url.database!=name or engine.url.host not in {'localhost','127.0.0.1','::1'}:
            raise RuntimeError('Unexpected benchmark engine')
        with engine.connect() as conn:
            if conn.scalar(text('SELECT current_database()'))!=name:
                raise RuntimeError('Unexpected benchmark database')
        @event.listens_for(SessionLocal,'after_begin')
        def set_timeouts(session,transaction,connection):
            if not transaction.nested:
                connection.execute(text("SET LOCAL statement_timeout = '25s'"))
                connection.execute(text("SET LOCAL lock_timeout = '15s'"))
        web=create_fixtures(SessionLocal,profile.channels,'web')
        booking=create_fixtures(SessionLocal,profile.channels,'book')
        for label,operation in (
            ('webhook',lambda:asyncio.run(webhook_stage(SessionLocal,web,profile))),
            ('booking_contention',lambda:booking_stage(SessionLocal,booking,profile)),
            ('outbox',lambda:asyncio.run(outbox_stage(SessionLocal,booking,profile)))):
            print(f'Running {label} ...',flush=True)
            report['stages'][label]=operation()
            print(f'{label}: '+('PASS' if report['stages'][label]['passed'] else 'FAIL'),flush=True)
        report['passed']=all(s['passed'] for s in report['stages'].values())
    except Exception as exc:
        report['passed']=False
        report['error_type']=type(exc).__name__
        # Only our fixed safe configuration errors may include text.
        if isinstance(exc,RuntimeError) and str(exc).startswith(('Benchmark requires','Unset PostgreSQL','Unexpected source','Unexpected benchmark','Alembic failed','Outbox job group')):
            report['error']=str(exc)
        else:
            report['error']='Check local DB role CREATEDB permission, btree_gist extension, migrations and application logs; raw exceptions suppressed.'
    finally:
        if engine is not None: engine.dispose()
    output=json.dumps(report,ensure_ascii=True,indent=2)
    print(output)
    if args.report:
        with args.report.open('x',encoding='utf-8') as f: f.write(output+'\n')
    return 0 if report['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
