"""P5 isolated DB benchmark. No app lifespan, credentials, or real provider calls."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, time, timezone
from decimal import Decimal
import json
import multiprocessing
import os
from pathlib import Path
import re
import subprocess
import time as timer
from uuid import UUID, uuid4

from scripts.performance_policy import PROFILES, PERF_MARKER, PERF_PROJECT, PERF_PORT, validate_perf_url, profile_report


def rss_mb():
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 1048576, 2)
    except (ImportError, OSError):
        pass
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)] + [(name,ctypes.c_size_t) for name in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage')]
        data = Counters(); data.cb = ctypes.sizeof(data)
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        fn = ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if fn(kernel.GetCurrentProcess(), ctypes.byref(data), data.cb):
            return round(data.WorkingSetSize / 1048576, 2)
    else:
        try:
            for line in Path('/proc/self/status').read_text().splitlines():
                if line.startswith('VmRSS:'):
                    return round(int(line.split()[1])/1024, 2)
        except OSError:
            pass
    return None


def verify_source():
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.pool import NullPool
    # No dotenv fallback; the launcher supplies a dedicated DSN.
    url = make_url(os.environ.get('DATABASE_URL',''))
    validate_perf_url(url, os.environ)
    engine = create_engine(url, poolclass=NullPool, hide_parameters=True, connect_args={'connect_timeout':5})
    try:
        with engine.connect() as c:
            if (c.scalar(text('SELECT current_database()')) != 'reservix_dev' or
                c.scalar(text('SELECT current_user')) != 'reservix_perf' or
                c.scalar(text('SELECT label FROM reservix_performance_marker')) != PERF_MARKER):
                raise RuntimeError('Unexpected P5 database identity')
    finally:
        engine.dispose()


def fixtures(factory, n, prefix, *, per_channel=6):
    from repositories.postgres import (TenantRepository, SalonRepository, EmployeeRepository,
        ServiceRepository, ScheduleRepository, ChannelRepository)
    from integrations.whatsapp.v2.contracts import ChannelConfig
    result=[]; config=None
    with factory.begin() as s:
        channels=ChannelRepository(s)
        for i in range(n):
            token=f'p5-{prefix}-{i:03d}-{uuid4().hex[:8]}'
            if i % per_channel == 0:
                # Unique synthetic identities. Never resolve this credential reference.
                channel=channels.create(name=f'P5 {token}',provider='whapi',provider_channel_id=token,
                    phone_number=f'+1555{prefix}{i:04d}',credential_ref='synthetic-not-a-token',
                    channel_type='shared',status='active')
                config=ChannelConfig(id=channel.id,provider=channel.provider,provider_channel_id=channel.provider_channel_id,
                    credential_ref=channel.credential_ref,status=channel.status)
            tenant=TenantRepository(s).create(name=f'P5 {token}')
            salon=SalonRepository(s).create(tenant_id=tenant.id,name=f'Salon {token}',city='Mostar',country='BA',currency='BAM',timezone='Europe/Sarajevo')
            employee=EmployeeRepository(s).create(tenant_id=tenant.id,salon_id=salon.id,name='Synthetic worker')
            sr=ServiceRepository(s)
            service=sr.create(tenant_id=tenant.id,salon_id=salon.id,name='Synthetic service',duration_minutes=30,price=Decimal('20.00'))
            sr.assign_to_employee(tenant_id=tenant.id,salon_id=salon.id,employee_id=employee.id,service_id=service.id)
            ScheduleRepository(s).replace_working_hours(tenant_id=tenant.id,salon_id=salon.id,employee_id=employee.id,day_of_week=0,intervals=[(time(9),time(16))])
            channels.link_salon(tenant_id=tenant.id,salon_id=salon.id,channel_id=config.id)
            result.append((tenant.id,salon.id,employee.id,service.id,config))
    return result


def unique_channels(rows):
    return list({r[4].id:r for r in rows}.values())


def db_status(factory, ids):
    from sqlalchemy import select, func
    from models import OutboundMessage
    with factory() as s:
        return dict(s.execute(select(OutboundMessage.status,func.count()).where(OutboundMessage.channel_id.in_(ids)).group_by(OutboundMessage.status)).all())


class FakeGateway:
    def __init__(self, delay=.02):
        self.calls=Counter(); self.delay=delay; self.fail=set()
    async def send_text(self, *, channel, recipient, text):
        from integrations.whatsapp.v2.contracts import SendResult
        from integrations.whatsapp.v2.exceptions import MessageDeliveryUnknownError
        self.calls[channel.id]+=1
        await asyncio.sleep(self.delay)
        if channel.id in self.fail:
            raise MessageDeliveryUnknownError('Synthetic ambiguous outcome')
        return SendResult(channel.id,uuid4().hex,'sent')
    async def send_menu(self, *, channel, recipient, text, **kwargs):
        return await self.send_text(channel=channel,recipient=recipient,text=text)


async def soak_stage(factory, rows, minutes):
    import httpx
    from fastapi import FastAPI
    from api.webhook_v2 import create_webhook_v2_router
    from integrations.whatsapp.v2.webhook_auth import WebhookAuthenticator
    from services.postgres.messaging.webhook_processor import WebhookProcessor
    from services.postgres.messaging.conversation_message_handler import ConversationMessageHandler
    from services.postgres.runtime.dynamic_channel_runtime import DynamicSupervisor
    from services.postgres.runtime.outbox_worker import OutboxWorker
    from scripts.load_test import counts
    from scripts.load_policy import summarize
    from models import ProcessedWebhookMessage, ConversationSession, OutboundMessage
    configs=[r[4] for r in unique_channels(rows)]; ids=[c.id for c in configs]
    secrets={c.id:uuid4().hex+uuid4().hex for c in configs}
    app=FastAPI(); app.include_router(create_webhook_v2_router(processor=WebhookProcessor(session_factory=factory,
        message_handler=ConversationMessageHandler()),authenticator=WebhookAuthenticator({WebhookAuthenticator.variable_name(k):v for k,v in secrets.items()})))
    fake=FakeGateway(); desired={c.id:('eligible',(c.provider_channel_id,)) for c in configs}
    sup=DynamicSupervisor(ids,lambda:desired.copy(),lambda cid:OutboxWorker(session_factory=factory,gateway=fake,channel_id=cid),concurrency=4)
    stop=asyncio.Event(); task=asyncio.create_task(sup.run(stop)); samples=[]; memory=[]; accepted=processed=duplicates=ignored=0; sequence=0
    start=timer.monotonic(); deadline=start+minutes*60; cpu=timer.process_time(); timed_out=False
    semaphore=asyncio.Semaphore(4)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app,raise_app_exceptions=False),base_url='http://benchmark.invalid',trust_env=False) as client:
            async def send(c, payload):
                async with semaphore:
                    t=timer.perf_counter()
                    try:
                        res=await client.post(f'/webhook/v2/{c.id}',json=payload,headers={'X-Reservix-Webhook-Secret':secrets[c.id]})
                        return f'http_{res.status_code}',(timer.perf_counter()-t)*1000,res.json() if res.status_code==200 else {}
                    except Exception as exc:
                        return 'error_'+type(exc).__name__,(timer.perf_counter()-t)*1000,{}
            while timer.monotonic()<deadline:
                if task.done(): raise RuntimeError('Synthetic supervisor stopped')
                tick=timer.monotonic(); sequence+=1
                jobs=[]
                for c in configs:
                    payload={'channel_id':c.provider_channel_id,'event':{'type':'messages','event':'post'},'messages':[{'id':uuid4().hex,'from_me':False,'type':'text','chat_id':f'1555040{sequence:04d}@s.whatsapp.net','timestamp':int(datetime.now(timezone.utc).timestamp()),'text':{'body':'Izbornik'}}]}
                    jobs.append(send(c,payload))
                    if sequence%10==0: jobs.append(send(c,payload))
                for outcome,ms,data in await asyncio.gather(*jobs):
                    samples.append((outcome,ms))
                    if outcome=='http_200':
                        accepted+=1; processed+=data['processed']; duplicates+=data['duplicates']; ignored+=data['ignored']
                memory.append({'elapsed_seconds':round(timer.monotonic()-start,2),'rss_mb':rss_mb()})
                await asyncio.sleep(max(0,min(10-(timer.monotonic()-tick),deadline-timer.monotonic())))
            end=timer.monotonic()+90
            while True:
                state=await asyncio.to_thread(db_status,factory,ids)
                if not state.get('pending',0) and not state.get('sending',0): break
                if timer.monotonic()>=end or task.done(): timed_out=True; break
                await asyncio.sleep(.5)
    finally:
        stop.set(); await task
    state=db_status(factory,ids); expected=sequence*len(ids)
    db_processed=counts(factory,ProcessedWebhookMessage,ProcessedWebhookMessage.channel_id.in_(ids))
    db_sessions=counts(factory,ConversationSession,ConversationSession.channel_id.in_(ids))
    db_single_attempt=counts(factory,OutboundMessage,OutboundMessage.channel_id.in_(ids),OutboundMessage.status=='sent',OutboundMessage.attempts==1)
    wall=timer.monotonic()-start
    report=summarize(samples,wall)
    report.update(rounds=sequence,expected_unique=expected,processed=processed,duplicates=duplicates,ignored=ignored,
        db_processed=db_processed,db_sessions=db_sessions,db_single_attempt=db_single_attempt,status_counts=state,
        fake_provider_calls=sum(fake.calls.values()),rss_samples=memory,python_cpu_seconds=round(timer.process_time()-cpu,2),timed_out=timed_out)
    report['passed']=(sequence>0 and not timed_out and set(report['outcomes'])=={'http_200'} and ignored==0 and
        accepted==processed+duplicates and processed==expected==db_processed==db_sessions==db_single_attempt==sum(fake.calls.values()) and state=={'sent':expected})
    return report


def claim_then_exit(db_name, cid):
    # A separate, real worker process commits a claim then dies, before any HTTP.
    from sqlalchemy import text
    from core.database import SessionLocal, engine
    from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
    if (not re.fullmatch(r'reservix_load_[0-9a-f]{12}',db_name) or engine.url.database!=db_name or
            engine.url.host!='127.0.0.1' or engine.url.port!=PERF_PORT or engine.url.username!='reservix_perf'):
        os._exit(78)
    with SessionLocal.begin() as s:
        if s.scalar(text('SELECT current_database()'))!=db_name or s.scalar(text('SELECT current_user'))!='reservix_perf':
            os._exit(78)
        claim=OutboxDispatchRepository(s).claim_next(channel_id=UUID(cid),lease_seconds=2)
        if claim is None: os._exit(78)
    os._exit(77)


def restart_test_db(cid):
    # Only the runner may opt in. Recheck local Docker context and exact labels/port.
    if os.environ.get('DOCKER_HOST') or os.environ.get('DOCKER_CONTEXT'):
        raise RuntimeError('Docker routing overrides are not permitted for restart test')
    def docker(*args):
        return subprocess.check_output(['docker',*args],text=True,timeout=100).strip()
    context=docker('context','show')
    endpoint=json.loads(docker('context','inspect',context,'--format','{{json .Endpoints.docker.Host}}'))
    if not endpoint.startswith(('unix://','npipe://')): raise RuntimeError('Local Docker context required')
    if not re.fullmatch(r'[a-f0-9]{64}',cid): raise RuntimeError('Invalid performance container ID')
    info=json.loads(docker('inspect',cid))[0]; labels=info['Config']['Labels']; bindings=info['HostConfig']['PortBindings']
    if (labels.get('com.docker.compose.project')!=PERF_PROJECT or labels.get('com.docker.compose.service')!='postgres' or
        bindings.get('5432/tcp')!=[{'HostIp':'127.0.0.1','HostPort':str(PERF_PORT)}]):
        raise RuntimeError('Refusing to restart a non-P5 container')
    docker('restart','--time','30',cid)
    end=timer.monotonic()+90
    while timer.monotonic()<end:
        health=docker('inspect','--format','{{.State.Health.Status}}',cid)
        if health=='healthy': return
        timer.sleep(2)
    raise RuntimeError('P5 database did not recover after restart')


async def recovery_stage(factory, engine, rows, db_name, restart_container):
    from sqlalchemy import text, select
    from models import OutboundMessage
    from repositories.postgres.outbox_repository import OutboxRepository
    from repositories.postgres.outbox_dispatch_repository import OutboxDispatchRepository
    from services.postgres.runtime.outbox_worker import OutboxWorker
    ids=[r[4].id for r in unique_channels(rows)]
    a,b=ids
    def enqueue(cid, number):
        with factory.begin() as s:
            return OutboxRepository(s).enqueue(channel_id=cid,inbound_message_id=uuid4().hex,recipient_type='phone',recipient_value=f'+1555060{number:04d}',text='Synthetic recovery').id
    crash=enqueue(a,1); peer=enqueue(b,2)
    p=multiprocessing.get_context('spawn').Process(target=claim_then_exit,args=(db_name,str(a)))
    p.start(); await asyncio.to_thread(p.join,45)
    if p.is_alive(): p.terminate(); p.join(); raise RuntimeError('Synthetic claim process timed out')
    if p.exitcode!=77: raise RuntimeError('Synthetic claim process did not commit')
    with factory() as s:
        initial=s.get(OutboundMessage,crash).status
    restarted=False; restart_seconds=None
    if restart_container:
        # Keep the original pool: the next checkout must detect stale connections.
        t=timer.monotonic(); await asyncio.to_thread(restart_test_db,restart_container)
        restart_seconds=round(timer.monotonic()-t,2); restarted=True
    await asyncio.sleep(2.1)
    fake=FakeGateway()
    wa=OutboxWorker(session_factory=factory,gateway=fake,channel_id=a)
    wb=OutboxWorker(session_factory=factory,gateway=fake,channel_id=b)
    await wa.run_once(); await wb.run_once()
    # Simulate provider acceptance becoming ambiguous on channel A; B stays healthy.
    ambiguous=enqueue(a,3); peer2=enqueue(b,4); fake.fail.add(a)
    await asyncio.gather(wa.run_once(),wb.run_once())
    before=sum(fake.calls.values())
    await asyncio.gather(wa.run_once(),wb.run_once())
    with factory() as s:
        actual={str(row.id):{'status':row.status,'attempts':row.attempts} for row in s.scalars(select(OutboundMessage).where(OutboundMessage.id.in_([crash,peer,ambiguous,peer2])))}
    expected={str(crash):{'status':'unknown','attempts':1},str(ambiguous):{'status':'unknown','attempts':1},str(peer):{'status':'sent','attempts':1},str(peer2):{'status':'sent','attempts':1}}
    return dict(passed=initial=='sending' and actual==expected and before==sum(fake.calls.values())==3 and fake.calls[a]==1 and fake.calls[b]==2,
        crashed_process_exit=p.exitcode,initial_claim_status=initial,actual=actual,expected=expected,
        fake_provider_calls=sum(fake.calls.values()),postgres_container_restarted=restarted,postgres_restart_seconds=restart_seconds,
        note='Claim crash occurs before provider I/O; ambiguous provider outcome is separately simulated.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=PROFILES,required=True)
    parser.add_argument('--report',type=Path,required=True)
    parser.add_argument('--soak-minutes',type=int,default=0)
    parser.add_argument('--recovery',action='store_true')
    parser.add_argument('--restart-container')
    args=parser.parse_args()
    if args.report.exists(): parser.error('Report already exists')
    if not 0<=args.soak_minutes<=120 or (args.restart_container and not args.recovery): parser.error('Invalid test scope')
    profile=PROFILES[args.profile]; engine=None; start=timer.monotonic(); cpu=timer.process_time()
    report={'profile':args.profile,'configuration':profile_report(profile),'stages':{},'rss_start_mb':rss_mb()}
    current_stage='prepare_database'
    try:
        verify_source()
        from scripts.load_test import prepare_database, webhook_stage, booking_stage, outbox_stage
        from sqlalchemy import event,text
        name=prepare_database(); report['database']=name
        from core.database import SessionLocal, engine
        import models
        if engine.url.database!=name: raise RuntimeError('Unexpected benchmark engine')
        with engine.connect() as c:
            if c.scalar(text('SELECT current_database()'))!=name or c.scalar(text('SELECT current_user'))!='reservix_perf': raise RuntimeError('Unexpected benchmark DB')
        @event.listens_for(SessionLocal,'after_begin')
        def limits(session,transaction,connection):
            if not transaction.nested:
                connection.execute(text("SET LOCAL statement_timeout = '30s'"))
                connection.execute(text("SET LOCAL lock_timeout = '5s'"))
                connection.execute(text("SET LOCAL idle_in_transaction_session_timeout = '45s'"))
        current_stage='fixtures'
        web=fixtures(SessionLocal,profile.salons,'010',per_channel=profile.salons_per_channel)
        booking=fixtures(SessionLocal,profile.salons,'020',per_channel=profile.salons_per_channel)
        operations=[('webhook',lambda:asyncio.run(webhook_stage(SessionLocal,unique_channels(web),profile))),
            ('booking_contention',lambda:booking_stage(SessionLocal,booking,profile)),
            ('outbox',lambda:asyncio.run(outbox_stage(SessionLocal,unique_channels(booking),profile)))]
        if args.recovery:
            operations.append(('recovery',lambda:asyncio.run(recovery_stage(SessionLocal,engine,fixtures(SessionLocal,2,'030',per_channel=1),name,args.restart_container))))
        if args.soak_minutes:
            operations.append(('soak',lambda:asyncio.run(soak_stage(SessionLocal,fixtures(SessionLocal,profile.salons,'040',per_channel=profile.salons_per_channel),args.soak_minutes))))
        for label,op in operations:
            current_stage=label
            print('Running '+label,flush=True); result=op(); report['stages'][label]=result
            print(label+': '+('PASS' if result['passed'] else 'FAIL'),flush=True)
            if label=='webhook': result['p95_under_3000ms']=result['latency_ms']['p95'] is not None and result['latency_ms']['p95']<=3000
            if not result['passed']: break
        report['passed']=len(report['stages'])==len(operations) and all(s['passed'] for s in report['stages'].values())
    except Exception as exc:
        report['passed']=False; report['error_type']=type(exc).__name__; report['failed_stage']=current_stage
        report['error']='P5 stage failed; check isolated DB, migration and local logs. Raw diagnostics suppressed.'
    finally:
        if engine is not None: engine.dispose()
    report.update(wall_seconds=round(timer.monotonic()-start,2),python_cpu_seconds=round(timer.process_time()-cpu,2),rss_end_mb=rss_mb())
    with args.report.open('x',encoding='utf-8') as f: json.dump(report,f,indent=2,ensure_ascii=True); f.write('\n')
    print('Report: '+str(args.report),flush=True)
    return 0 if report['passed'] else 1

if __name__=='__main__':
    multiprocessing.freeze_support()
    raise SystemExit(main())
