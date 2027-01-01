"""Reservix phase 1: add a platform-only React layout to the existing checkout."""
from pathlib import Path
import argparse
import sys
import re

IMPORT = "import SuperadminLayout from './SuperadminLayout';"
BRANCH = '''  if (directory && role === 'superadmin') {
    return <SuperadminLayout user={user} refresh={refresh} onLogout={onLogout}
      logout={logout} busy={busy} logoutError={logoutError}/>;
  }'''
PLATFORM = """const platformMenu = [
  item('dashboard','Pregled sustava','dashboard','Operativni pregled platforme.'),
  item('tenants','Saloni','building','Poslovni subjekti i saloni.'),
  item('accounts','Korisnički računi','users','Vlasnici i korisnički računi.'),
  item('channels','WhatsApp kanali','channel','Kanali, povezivanje i status.'),
  item('monitoring','Monitoring','activity','Zdravlje kanala i tehničke zaštite.'),
  item('outbox','Outbox','message','Red poruka i statusi isporuke.'),
  item('incidents','Incidenti','activity','Tehnički incidenti i upozorenja.'),
  item('maintenance','Održavanje','settings','Stanje pozadinskih poslova.'),
  item('audit','Audit log','shield','Povijest sigurnosnih akcija.'),
  profile,
];"""


def patch_layout(text):
    if IMPORT not in text:
        anchor = "import AdminIcon from './AdminIcon';"
        if text.count(anchor) != 1:
            raise ValueError('AdminLayout: import anchor not found or ambiguous')
        text = text.replace(anchor, anchor + '\n' + IMPORT, 1)
    if BRANCH not in text:
        anchor = "  const refresh = () => {setDirectory(null);setError('');setRetry(n=>n+1);};"
        if text.count(anchor) != 1 or "<SuperadminLayout" in text:
            raise ValueError('AdminLayout: integration anchor missing or existing custom Superadmin')
        text = text.replace(anchor, anchor + '\n' + BRANCH, 1)
    return text


def patch_policy(text):
    if PLATFORM in text:
        return text
    # platform menu is an isolated array; no nested array entries in existing definition.
    pattern = r'(?ms)^const platformMenu = \[.*?\];'
    matches = list(re.finditer(pattern, text))
    if len(matches) != 1:
        raise ValueError('workspacePolicy: platformMenu not found or ambiguous')
    old = matches[0].group(0)
    ids = re.findall(r"item\('([^']+)'", old)
    expected = ['dashboard','tenants','accounts','channels','subscriptions','monitoring','outbox','maintenance','audit']
    if ids != expected or 'profile' not in old:
        raise ValueError('workspacePolicy: unexpected custom platform menu, merge manually')
    return text[:matches[0].start()] + PLATFORM + text[matches[0].end():]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', default='.', help='Repository root')
    parser.add_argument('--check', action='store_true', help='Check without writing')
    args=parser.parse_args()
    root=Path(args.root).resolve()
    src=Path(__file__).resolve().parent
    folder=root/'frontend/src/layouts'
    policy=root/'frontend/src/features/workspace/workspacePolicy.js'
    layout=folder/'AdminLayout.jsx'
    try:
        changes={layout:patch_layout(layout.read_text(encoding='utf-8')),
                 policy:patch_policy(policy.read_text(encoding='utf-8'))}
        for name in ('SuperadminLayout.jsx','SuperadminLayout.module.css','SuperadminLayout.test.jsx'):
            target=folder/name
            new=(src/name).read_text(encoding='utf-8')
            if target.exists() and target.read_text(encoding='utf-8') != new:
                raise ValueError('Refusing to overwrite customized file: '+str(target))
            changes[target]=new
        # Validate all changes before writing; never replace whole existing layout/policy.
        for target,new in changes.items():
            if target.exists() and target.read_text(encoding='utf-8')==new:
                print('Unchanged:', target.relative_to(root))
            else:
                print('Would update:' if args.check else 'Updating:',target.relative_to(root))
                if not args.check: target.write_text(new,encoding='utf-8')
        print('Check passed.' if args.check else 'Installed. Run frontend tests and build.')
    except (OSError,ValueError) as exc:
        print('Stopped:',exc,file=sys.stderr)
        return 1
    return 0

if __name__=='__main__':
    sys.exit(main())
