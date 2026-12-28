"""Reservix v2: organize services without changing behavior or database schema.
Run from backend on reservix-v2. --check previews; default applies locally.
No database access, network access, git add, commit or push.
"""
import argparse
import ast
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys

GROUPS = {
    'booking': ('availability_service', 'booking_service', 'customer_service',
                'slot_packing', 'exceptions'),
    'messaging': ('conversation_message_handler', 'webhook_processor',
                  'delivery_reconciliation', 'reconciliation_policy',
                  'reminder_policy', 'reminder_queue', 'reminder_recipient', 'reminder_service'),
    'runtime': ('health_scheduler', 'maintenance_scheduler', 'monitoring_scheduler',
                'multi_channel_runtime', 'reconciliation_scheduler', 'reminder_scheduler',
                'outbox_worker'),
}
MODULES = {name: group for group, names in GROUPS.items() for name in names}
PREFIX = 'services.postgres'
BASE = Path('backend/services/postgres')
REPORTS = ('load_smoke.json', 'load_report.json', 'stress_report.json')
TEXT_EXTENSIONS = {'.py', '.md', '.rst', '.txt', '.ini', '.cfg', '.toml', '.yaml',
                   '.yml', '.sh', '.bat', '.cmd', '.ps1', '.mako'}
IGNORES = ('/backend/apply_*.py', '/backend/artifacts/', '/backend/load_smoke.json',
           '/backend/load_report.json', '/backend/stress_report.json')
MODULE_RE = re.compile(r'(?<![\w.])services\.postgres\.(' + '|'.join(MODULES) + r')(?![\w])')
# Match paths preceded by backend/ or other parent paths as well.
PATH_RE = re.compile(r'(?<![\w])services([/\\])postgres\1(' + '|'.join(MODULES) + r')(?![\w])')
README = '''# Reservix v2 backend

## Layout

- `main.py`: FastAPI composition root, application lifespan and health endpoints.
- `api/`: HTTP boundary; webhook routes today, authentication and admin routes as they are implemented.
- `core/`: configuration, database, logging and shared policies.
- `models/`: SQLAlchemy schema. Keep model registration in `models/__init__.py`.
- `repositories/postgres/`: database queries and persistence; no independent commits.
- `services/postgres/booking/`: availability, booking, customer and slot-packing logic.
- `services/postgres/messaging/`: webhook processing, conversation handler, reminders and delivery reconciliation.
- `services/postgres/runtime/`: worker and scheduler execution, multi-channel orchestration.
- `services/postgres/__init__.py`: existing public service exports, retained for callers.
- `conversations/v2/`: conversation state, menus and flows.
- `integrations/whatsapp/v2/`: provider contracts, adapter, authentication and parsing.
- `messages/`: message formatting helpers.
- `alembic/`: historical schema migrations; no revisions are moved or rewritten as part of this layout.
- `scripts/`: operational and local benchmarking tools.
- `tests/unit/`, `tests/integration/postgres/`: regression suites.
- `artifacts/benchmarks/`: optional local benchmark outputs (not tracked by Git).

The layout change does not add authentication, admin endpoints or production configuration.
Add auth/admin packages as functionality is implemented; keep HTTP authorization at the
API boundary and reuse scoped service/repository operations. Do not copy reservation logic.
Keep database transactions owned by the existing service/processor/caller boundaries.

## Local verification (Windows CMD, from backend)

```cmd
python -m alembic current
python -m alembic heads
set RUN_POSTGRES_TESTS=1
python -m unittest discover -s tests/unit -v && python -m unittest discover -s tests/integration/postgres -v
```

Optional isolated benchmark (creates a new local load database):

```cmd
mkdir artifacts\\benchmarks
python -m scripts.load_test --profile smoke --report artifacts/benchmarks/load_smoke.json
```

Do not run integration tests against a production database. Do not commit secrets,
local patch installers or generated benchmark outputs.
'''


def git(cwd, *args):
    result = subprocess.run(['git', *args], cwd=cwd, check=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    return result.stdout


def rewrite_import_from(source, path):
    """Convert `from services.postgres import module` (including aliases).

    Public class/function exports from services.postgres remain unchanged.
    Byte offsets from AST are UTF-8 offsets; edit bytes to preserve Unicode.
    """
    tree = ast.parse(source, filename=str(path))
    data = source.encode('utf-8')
    lines = data.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    edits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level and path.parent == BASE and path.stem in MODULES:
            raise ValueError(f'Relative import in moved module needs manual review: {path}:{node.lineno}')
        if node.level or node.module != PREFIX or not any(a.name in MODULES for a in node.names):
            continue
        groups = defaultdict(list)
        for a in node.names:
            module = PREFIX + ('.' + MODULES[a.name] if a.name in MODULES else '')
            groups[module].append(a.name + (' as ' + a.asname if a.asname else ''))
        start = offsets[node.lineno - 1] + node.col_offset
        end = offsets[node.end_lineno - 1] + node.end_col_offset
        # Separate statements on the same logical line; works in nested scopes too.
        replacement = '; '.join(f'from {m} import {", ".join(names)}' for m, names in groups.items())
        edits.append((start, end, replacement.encode('utf-8')))
    for start, end, replacement in sorted(edits, reverse=True):
        data = data[:start] + replacement + data[end:]
    return data.decode('utf-8')


def rewrite(raw, path):
    bom = raw.startswith(b'\xef\xbb\xbf')
    source = raw.decode('utf-8-sig' if bom else 'utf-8')
    if path.suffix == '.py':
        source = rewrite_import_from(source, path)
    source = MODULE_RE.sub(lambda m: PREFIX + '.' + MODULES[m[1]] + '.' + m[1], source)
    source = PATH_RE.sub(lambda m: m[1].join(('services', 'postgres', MODULES[m[2]], m[2])), source)
    result = source.encode('utf-8')
    return (b'\xef\xbb\xbf' + result) if bom else result


def prepare(root):
    """Return a complete file-write/delete plan without touching disk."""
    files = {Path(p.decode('utf-8')) for p in git(root, 'ls-files', '-z').split(b'\0') if p}
    moves = {BASE / (name + '.py'): BASE / group / (name + '.py')
             for name, group in MODULES.items()}
    if not all(p in files and (root/p).is_file() for p in moves):
        missing = [str(p) for p in moves if p not in files or not (root/p).is_file()]
        raise ValueError('Missing tracked source files (already reorganized or wrong branch): ' + ', '.join(missing))
    for group in GROUPS:
        if (root/BASE/group).exists():
            raise ValueError(f'Package already exists: {BASE/group}; refusing overwrite')
    changes = {}
    for path in sorted(files):
        if path.suffix.lower() not in TEXT_EXTENSIONS or not (root/path).is_file():
            continue
        # Never edit historical migrations; they should not import service modules.
        if path.is_relative_to(Path('backend/alembic/versions')):
            raw = (root/path).read_bytes()
            if MODULE_RE.search(raw.decode('utf-8-sig')):
                raise ValueError(f'Historical migration references moved service: {path}')
            continue
        raw = (root/path).read_bytes()
        updated = rewrite(raw, path)
        target = moves.get(path, path)
        if target != path or updated != raw:
            if path.suffix == '.py':
                compile(updated, str(target), 'exec')
            changes[target] = updated
            if target != path:
                changes[path] = None
    for group in GROUPS:
        target = BASE / group / '__init__.py'
        changes[target] = f'"""Reservix {group} services."""\n'.encode()
    for name in REPORTS:
        old = Path('backend') / name
        new = Path('backend/artifacts/benchmarks') / name
        if (root/old).is_file():
            if (root/new).exists():
                raise ValueError(f'Benchmark destination already exists: {new}')
            changes[new] = (root/old).read_bytes()
            changes[old] = None
    ignore = Path('.gitignore')
    raw = (root/ignore).read_bytes() if (root/ignore).exists() else b''
    existing = set(raw.decode('utf-8-sig').splitlines())
    missing = [line for line in IGNORES if line not in existing]
    if missing:
        changes[ignore] = raw.rstrip(b'\r\n') + b'\n\n# Reservix local installers and benchmark artifacts\n' + ('\n'.join(missing) + '\n').encode()
    readme = Path('backend/README.md')
    if (root/readme).exists():
        raise ValueError('backend/README.md already exists; refusing overwrite')
    changes[readme] = README.encode('utf-8')
    # Validate the whole changed source tree before applying. Guard against
    # relative imports in services/postgres/__init__ that reference moved files.
    for path, data in changes.items():
        if data is not None and path.suffix == '.py':
            compile(data, str(path), 'exec')
    return changes


def apply(root, changes):
    originals = {p: (root/p).read_bytes() if (root/p).is_file() else None for p in changes}
    touched = []
    try:
        # Write destinations first, then remove old paths. Preserve file bytes for rollback.
        for p, data in changes.items():
            if data is None:
                continue
            target = root/p
            target.parent.mkdir(parents=True, exist_ok=True)
            touched.append(p)
            target.write_bytes(data)
        for p, data in changes.items():
            if data is None:
                touched.append(p)
                (root/p).unlink()
    except BaseException:
        for p in reversed(touched):
            target = root/p
            original = originals[p]
            if original is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(original)
        # Empty newly created directories can remain; remove only if empty.
        for group in GROUPS:
            try:
                (root/BASE/group).rmdir()
            except OSError:
                pass
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Preview without writing')
    args = parser.parse_args()
    here = Path.cwd().resolve()
    root = Path(git(here, 'rev-parse', '--show-toplevel').decode().strip()).resolve()
    if here != root/'backend' or not (here/'alembic.ini').is_file():
        raise ValueError('Run from Reservix backend directory')
    if git(root, 'branch', '--show-current').decode().strip() != 'reservix-v2':
        raise ValueError('Expected reservix-v2 branch')
    if git(root, 'status', '--porcelain', '--untracked-files=no').strip():
        raise ValueError('Tracked changes exist; commit them before reorganizing')
    changes = prepare(root)
    print('Service modules to move:', len(MODULES))
    print('File writes/deletions:', len(changes))
    for group, modules in GROUPS.items():
        print(f'  services/postgres/{group}/: {", ".join(modules)}')
    if args.check:
        print('Preview only. No changes made.')
        return
    apply(root, changes)
    print('Layout updated. No DB changes and no git staging. Run regression tests before commit.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError, SyntaxError) as exc:
        print(f'Aborted: {exc}', file=sys.stderr)
        sys.exit(1)
