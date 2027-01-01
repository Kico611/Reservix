"""Add an explicit index route to the existing Superadmin layout."""
from pathlib import Path
import argparse
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', default='.')
parser.add_argument('--check', action='store_true')
args = parser.parse_args()
p = Path(args.root) / 'frontend/src/layouts/SuperadminLayout.jsx'
anchor = '''            <Route path="superadmin" element={<Navigate to={pathFor('dashboard')} replace/>}/>'''
new = '''            <Route index element={<Navigate to={pathFor('dashboard')} replace/>}/>'''
try:
    with p.open('r', encoding='utf-8', newline='') as f:
        old = f.read()
    if new in old:
        print('Index route already installed.')
    elif old.count(anchor) != 1 or '<Route index' in old:
        raise ValueError('Unexpected layout; no files changed.')
    else:
        sep = '\r\n' if '\r\n' in old else '\n'
        if not args.check:
            with p.open('w', encoding='utf-8', newline='') as f:
                f.write(old.replace(anchor, new + sep + anchor, 1))
        print('Check passed.' if args.check else 'Root route updated. Run frontend tests.')
except (OSError, ValueError) as exc:
    print('Stopped:', exc, file=sys.stderr)
    sys.exit(1)
