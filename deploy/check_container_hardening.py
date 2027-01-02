"""P3.4: inspect only safe fields of running local rehearsal containers."""
import json
import subprocess
import sys
from pathlib import Path

COMPOSE = ['docker', 'compose', '-f', 'compose.production.yml']

def capture(*args):
    result = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
    if result.returncode != 0:
        # Do not print potentially sensitive Docker output.
        raise RuntimeError('Docker command failed; verify containers are running and healthy')
    return result.stdout.strip()


def inspect(cid, field):
    return json.loads(capture('docker', 'inspect', '--format', '{{json .' + field + '}}', cid))


def check(name, condition):
    print(('PASS ' if condition else 'FAIL ') + name)
    return bool(condition)


def main():
    if not Path('compose.production.yml').is_file():
        raise RuntimeError('Run from project root')
    checks = []
    for service in ('backend', 'web', 'postgres'):
        cid = capture(*COMPOSE, 'ps', '-q', service)
        if not cid or len(cid.splitlines()) != 1:
            raise RuntimeError('Expected exactly one running container for ' + service)
        checks.append(check(service + ' healthy', inspect(cid, 'State.Health.Status') == 'healthy'))
        ports = inspect(cid, 'NetworkSettings.Ports') or {}
        published = [(key, binding) for key, bindings in ports.items() for binding in (bindings or [])]
        if service == 'web':
            checks.append(check('web only published on loopback:8082', len(published) == 1 and published[0][0] == '8080/tcp' and published[0][1].get('HostIp') == '127.0.0.1' and published[0][1].get('HostPort') == '8082'))
        else:
            checks.append(check(service + ' has no published ports', not published))
        if service == 'postgres':
            continue
        host = inspect(cid, 'HostConfig')
        expected = 256 if service == 'backend' else 128
        checks.extend([
            check(service + ' read-only root filesystem', host.get('ReadonlyRootfs') is True),
            check(service + ' not privileged', host.get('Privileged') is False),
            check(service + ' drops ALL capabilities', 'ALL' in (host.get('CapDrop') or []) and not host.get('CapAdd')),
            check(service + ' no-new-privileges', any(x in ('no-new-privileges', 'no-new-privileges:true', 'no-new-privileges=true') for x in (host.get('SecurityOpt') or []))),
            check(service + ' PID limit', host.get('PidsLimit') == expected),
            check(service + ' tmpfs /tmp', '/tmp' in (host.get('Tmpfs') or {})),
        ])
        if service == 'backend':
            opts = set((host.get('Tmpfs') or {}).get('/tmp', '').split(','))
            checks.append(check('backend tmpfs restricted', {'noexec','nosuid','nodev'} <= opts))
        uid = capture(*COMPOSE, 'exec', '-T', service, 'id', '-u')
        checks.append(check(service + ' runs as non-root', uid.isdecimal() and int(uid) > 0))
        status = capture(*COMPOSE, 'exec', '-T', service, 'cat', '/proc/1/status')
        fields = dict(line.split(':', 1) for line in status.splitlines() if ':' in line)
        checks.append(check(service + ' PID 1 effective capabilities zero', int(fields.get('CapEff','1').strip(),16) == 0))
        checks.append(check(service + ' PID 1 no new privileges', fields.get('NoNewPrivs','').strip() == '1'))
    if not all(checks):
        print('P3.4 check failed. Do not proceed to cutover.')
        return 1
    print(f'P3.4 checks passed ({len(checks)}/{len(checks)}). Runtime load and live provider tests remain pending.')
    return 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        sys.exit('Stopped: ' + (str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__))
