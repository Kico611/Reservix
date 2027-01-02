"""Run P5 on an independent, local disposable PostgreSQL Compose project.
Does not touch the development/production Compose files or run actual providers.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import secrets
import subprocess
import sys
import threading
import time
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
BACKEND=ROOT/'backend'
# This import is pure Python; does not initialize application settings or DB.
sys.path.insert(0,str(BACKEND))
from scripts.performance_policy import MATRIX, PERF_PROJECT, PERF_PORT, PERF_USER

SECRET=ROOT/'deploy'/'secrets'/'performance.env'
LOCK=SECRET.with_suffix('.lock')
COMPOSE=ROOT/'compose.performance.yml'


def local_context():
    if os.environ.get('DOCKER_HOST') or os.environ.get('DOCKER_CONTEXT'):
        raise RuntimeError('Unset DOCKER_HOST / DOCKER_CONTEXT for P5')
    context=subprocess.check_output(['docker','context','show'],text=True,timeout=15).strip()
    endpoint=json.loads(subprocess.check_output(['docker','context','inspect',context,'--format','{{json .Endpoints.docker.Host}}'],text=True,timeout=15))
    if not isinstance(endpoint,str) or not endpoint.startswith(('unix://','npipe://')):
        raise RuntimeError('P5 requires a local Docker context')


def password_file():
    SECRET.parent.mkdir(parents=True,exist_ok=True)
    if not SECRET.exists():
        with SECRET.open('x',encoding='ascii') as f: f.write('RESERVIX_PERF_PASSWORD='+secrets.token_hex(32)+'\n')
        if os.name!='nt': SECRET.chmod(0o600)
    raw=SECRET.read_text(encoding='ascii').strip()
    if not re.fullmatch(r'RESERVIX_PERF_PASSWORD=[0-9a-f]{64}',raw):
        raise RuntimeError('Invalid dedicated P5 password file; do not reuse other credentials')
    return raw.split('=',1)[1]


def compose(*args, capture=False):
    env=os.environ.copy(); env.pop('RESERVIX_PERF_PASSWORD',None)
    cmd=['docker','compose','-p',PERF_PROJECT,'--project-directory',str(ROOT),'--env-file',str(SECRET),'-f',str(COMPOSE),*args]
    return subprocess.run(cmd,cwd=ROOT,env=env,check=True,text=True,capture_output=capture,timeout=240)


def verify_container():
    cid=compose('ps','-q','postgres',capture=True).stdout.strip()
    if not re.fullmatch(r'[0-9a-f]{64}',cid):
        # Compose can return a short ID; normalize through inspect, then check labels.
        if not re.fullmatch(r'[0-9a-f]{12}',cid): raise RuntimeError('Unexpected P5 container ID')
    info=json.loads(subprocess.check_output(['docker','inspect',cid],text=True,timeout=20))[0]
    labels=info['Config']['Labels']; binding=info['HostConfig']['PortBindings'].get('5432/tcp')
    if labels.get('com.docker.compose.project')!=PERF_PROJECT or labels.get('com.docker.compose.service')!='postgres' or binding!=[{'HostIp':'127.0.0.1','HostPort':str(PERF_PORT)}]:
        raise RuntimeError('Unexpected P5 container labels or port')
    if info.get('State',{}).get('Health',{}).get('Status')!='healthy': raise RuntimeError('P5 PostgreSQL not healthy')
    return info['Id']


def child_env(password, base=None):
    env=dict(os.environ if base is None else base)
    # Keep local dependency environment; remove inherited provider/runtime settings.
    for key in list(env):
        upper=key.upper()
        if upper.startswith(('RESERVIX_','WHAPI','PG')) or upper in {'DATABASE_URL','RUN_POSTGRES_TESTS','CORS_ORIGINS'}:
            env.pop(key,None)
    env.update(RESERVIX_ENV='development',RUN_POSTGRES_TESTS='0',
        DATABASE_URL=f'postgresql+psycopg://{PERF_USER}:{password}@127.0.0.1:{PERF_PORT}/reservix_dev')
    return env


def collect_stats(cid, stop, path):
    started=time.monotonic()
    with path.open('x',encoding='utf-8') as f:
        while not stop.is_set():
            try:
                raw=subprocess.check_output(['docker','stats','--no-stream','--format','{{json .}}',cid],text=True,timeout=12,stderr=subprocess.DEVNULL)
                data=json.loads(raw.strip())
                row={'elapsed_seconds':round(time.monotonic()-started,2)}
                for key in ('CPUPerc','MemUsage','MemPerc','PIDs','BlockIO','NetIO'):
                    row[key]=data.get(key)
            except (OSError,subprocess.SubprocessError,ValueError):
                row={'elapsed_seconds':round(time.monotonic()-started,2),'sample_unavailable':True}
            f.write(json.dumps(row)+'\n'); f.flush()
            if stop.wait(10): break


def docker_info():
    try:
        raw=subprocess.check_output(['docker','info','--format','{{json .NCPU}} {{json .MemTotal}}'],text=True,timeout=15,stderr=subprocess.DEVNULL).strip().split()
        return {'docker_cpus':int(raw[0]),'docker_memory_bytes':int(raw[1])}
    except (OSError,ValueError,IndexError,subprocess.SubprocessError): return {}


def run(args,password,cid):
    from scripts.performance_policy import PROFILES
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid4().hex[:8]
    folder=BACKEND/'artifacts'/'performance'/stamp; folder.mkdir(parents=True,exist_ok=False)
    profiles=list(MATRIX) if args.full else [args.profile]
    results=[]
    manifest={'run':stamp,'profiles':profiles,'machine':{'os':platform.system(),'arch':platform.machine(),'python':platform.python_version(),'host_logical_cpus':os.cpu_count(),**docker_info()},'results':results}
    env=child_env(password)
    for profile in profiles:
        report=folder/(profile+'.json'); stats=folder/(profile+'.postgres-stats.jsonl')
        command=[sys.executable,'-m','scripts.performance_matrix','--profile',profile,'--report',str(report)]
        recovery=(args.full and profile=='smoke') or args.recovery
        if recovery: command+=['--recovery','--restart-container',cid]
        soak=args.soak_minutes if (not args.full or profile=='salons100') else 0
        if soak: command+=['--soak-minutes',str(soak)]
        print('\n=== '+profile+' ===',flush=True)
        stop=threading.Event(); thread=threading.Thread(target=collect_stats,args=(cid,stop,stats),daemon=True); thread.start()
        try:
            proc=subprocess.run(command,cwd=BACKEND,env=env)
        finally:
            stop.set(); thread.join(timeout=15)
        if report.is_file():
            data=json.loads(report.read_text(encoding='utf-8'))
            stages=data.get('stages',{}); web=stages.get('webhook',{}); outbox=stages.get('outbox',{})
            row={'profile':profile,'passed':proc.returncode==0 and data.get('passed') is True,'database':data.get('database'),
                'webhook_p95_ms':web.get('latency_ms',{}).get('p95'),'webhook_ops_per_second':web.get('operations_per_second'),
                'outbox_sent_per_second':outbox.get('sent_per_second'),'report':report.name,'postgres_stats':stats.name,
                'stage_results':{name:stage.get('passed') for name,stage in stages.items()}}
        else: row={'profile':profile,'passed':False,'exit_code':proc.returncode,'postgres_stats':stats.name,'report_missing':True}
        results.append(row)
        manifest['passed']=len(results)==len(profiles) and all(r['passed'] for r in results)
        # Update after every completed profile. This is a new run directory.
        (folder/'summary.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
        if not row['passed']:
            print('Stopping after first failed profile; inspect JSON report.',flush=True); break
    print('\nSummary: '+str(folder/'summary.json'),flush=True)
    return 0 if manifest.get('passed') else 1


def main():
    p=argparse.ArgumentParser(description=__doc__); group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--prepare',action='store_true'); group.add_argument('--stop',action='store_true'); group.add_argument('--full',action='store_true'); group.add_argument('--profile',choices=MATRIX)
    p.add_argument('--soak-minutes',type=int,default=None); p.add_argument('--recovery',action='store_true',help='Crash a synthetic claimant and restart ONLY the P5 PostgreSQL container')
    args=p.parse_args()
    args.soak_minutes=(15 if args.full else 0) if args.soak_minutes is None else args.soak_minutes
    if not 0<=args.soak_minutes<=120 or (args.full and args.recovery) or ((args.prepare or args.stop) and (args.recovery or args.soak_minutes)): p.error('Invalid P5 options')
    have_lock=False
    try:
        local_context(); SECRET.parent.mkdir(parents=True,exist_ok=True)
        try:
            with LOCK.open('x',encoding='ascii') as f: f.write(str(os.getpid())+'\n')
            have_lock=True
        except FileExistsError: raise RuntimeError('A P5 runner lock exists; do not run concurrent suites') from None
        if args.stop:
            if not SECRET.exists(): raise RuntimeError('P5 has not been prepared')
            compose('stop','postgres'); return 0
        password=password_file()
        compose('config','--quiet'); compose('up','-d','--wait','postgres')
        cid=verify_container()
        if args.prepare: print('Isolated P5 PostgreSQL ready on 127.0.0.1:55433'); return 0
        return run(args,password,cid)
    except (RuntimeError,OSError,subprocess.SubprocessError,ValueError) as exc:
        print('P5 launcher stopped: '+(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__),file=sys.stderr); return 1
    finally:
        if have_lock: LOCK.unlink(missing_ok=True)

if __name__=='__main__': raise SystemExit(main())
