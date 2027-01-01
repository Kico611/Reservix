#!/usr/bin/env python3
"""Reservix v2: distinguish browser tabs from standalone PWA update UI."""
import argparse
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys

MARK = '// Reservix: standalone-only update UI v1'
TEST_MARK = '// Reservix: browser/PWA distinction regression tests v1'


def replace_once(text, pattern, replacement, name):
    result, count = re.subn(pattern, lambda _: replacement, text)
    if count != 1:
        raise ValueError(f'Unexpected source ({name}): expected one match, found {count}. Send current file.')
    return result


def controls(text):
    if MARK in text:
        return text
    edits = [
        (r'const\s+\{\s*status\s*,\s*message\s*,\s*check\s*,\s*apply\s*\}\s*=\s*usePwaUpdate\(\s*enabled\s*,\s*mandatory\s*\)\s*;',
         MARK + '\n  const requireUpdate = enabled && installed && mandatory;\n  const {status,message,check,apply}=usePwaUpdate(enabled,requireUpdate);', 'update hook'),
        (r"const\s+updateReady\s*=\s*\[\s*'update'\s*,\s*'reload'\s*,\s*'applying'\s*\]\.includes\(status\)\s*;",
         "const updateReady=installed && ['update','reload','applying'].includes(status);", 'update banner'),
        (r"const\s+blocked\s*=\s*mandatory\s*&&\s*status\s*!==\s*'ready'\s*;",
         "const blocked=requireUpdate && status!=='ready';", 'mandatory gate'),
        (r'const\s+didInstall\s*=\s*\(\)\s*=>\s*\{\s*setInstalled\(true\);\s*setPrompt\(null\);\s*setInstructions\(false\);\s*\}\s*;',
         'const didInstall = () => {setInstalled(standalone()); setHidden(true); setPrompt(null); setInstructions(false);};', 'installation event'),
        (r'const\s+showBar\s*=\s*enabled\s*&&\s*!blocked\s*&&\s*\(showInstall\s*\|\|\s*!online\s*\|\|\s*updateReady\s*\|\|\s*message\)\s*;',
         'const showBar = enabled && !blocked && (showInstall || !online || updateReady || (installed && message));', 'bar visibility'),
        (r'\{message\s*&&\s*<p\s+role="alert"', '{installed && message && <p role="alert"', 'update errors'),
    ]
    for pattern, replacement, name in edits:
        text = replace_once(text, pattern, replacement, name)
    return text


TESTS = '''
// Reservix: browser/PWA distinction regression tests v1
it.each(['checking','update','reload','applying','error'])('does not block a browser tab or show update UI when status is %s', (status)=>{
  vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  usePwaUpdate.mockReturnValue({status,message:'Update check error',check:vi.fn(),apply:vi.fn()});
  render(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  expect(screen.getByText('Prijava').disabled).toBe(false);
  expect(screen.getByText('Prijava').closest('[inert]')).toBeNull();
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByRole('button',{name:/Ažuriraj aplikaciju|Ažuriranje/})).toBeNull();
  expect(screen.queryByText('Update check error')).toBeNull();
  expect(usePwaUpdate).toHaveBeenLastCalledWith(true,false);
});
it('does not turn the original browser tab into standalone mode after installation',()=>{
  vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  usePwaUpdate.mockReturnValue({status:'update',message:'',check:vi.fn(),apply:vi.fn()});
  render(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  act(()=>window.dispatchEvent(new Event('appinstalled')));
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.queryByRole('button',{name:'Ažuriraj aplikaciju'})).toBeNull();
  expect(screen.queryByRole('button',{name:'Kako instalirati?'})).toBeNull();
  expect(screen.getByText('Prijava').disabled).toBe(false);
});
it('still recognizes iOS standalone even without display-mode support',()=>{
  vi.stubGlobal('matchMedia',()=>({matches:false,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  Object.defineProperty(navigator,'standalone',{configurable:true,value:true});
  usePwaUpdate.mockReturnValue({status:'update',message:'',check:vi.fn(),apply:vi.fn()});
  render(<PwaControls enabled mandatory>{blocked=><button disabled={blocked}>Prijava</button>}</PwaControls>);
  expect(screen.getByRole('dialog')).toBeTruthy();
  expect(screen.getByText('Prijava').disabled).toBe(true);
  expect(usePwaUpdate).toHaveBeenLastCalledWith(true,true);
});
it('retains nonblocking update notice inside an already admitted standalone panel',()=>{
  const apply=vi.fn();
  usePwaUpdate.mockReturnValue({status:'update',message:'',check:vi.fn(),apply});
  render(<PwaControls enabled mandatory={false}>{blocked=><button disabled={blocked}>Rezervacije</button>}</PwaControls>);
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByText('Rezervacije').disabled).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'Ažuriraj aplikaciju'}));
  expect(apply).toHaveBeenCalledTimes(1);
});
'''


def tests(text):
    if TEST_MARK in text:
        return text
    text = replace_once(text, r"import\s*\{\s*afterEach\s*,\s*expect\s*,\s*it\s*,\s*vi\s*\}\s*from\s*'vitest';", "import {afterEach,beforeEach,expect,it,vi} from 'vitest';", 'test import')
    text = replace_once(text, r"import\s*\{\s*cleanup\s*,\s*fireEvent\s*,\s*render\s*,\s*screen\s*\}\s*from\s*'@testing-library/react';", "import {act,cleanup,fireEvent,render,screen} from '@testing-library/react';", 'test act import')
    text = replace_once(text, r'afterEach\(\(\)\s*=>\s*\{\s*cleanup\(\);\s*vi\.clearAllMocks\(\);\s*\}\);', '''const originalStandalone = Object.getOwnPropertyDescriptor(navigator,'standalone');
beforeEach(()=>{
  vi.stubGlobal('matchMedia',()=>({matches:true,addEventListener:vi.fn(),removeEventListener:vi.fn()}));
  Object.defineProperty(navigator,'standalone',{configurable:true,value:false});
});
afterEach(()=>{
  cleanup();vi.clearAllMocks();vi.unstubAllGlobals();
  if(originalStandalone)Object.defineProperty(navigator,'standalone',originalStandalone);
  else delete navigator.standalone;
});''', 'test setup')
    return text.rstrip() + '\n' + TESTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    root = Path.cwd()
    base = root / 'frontend/src/pwa'
    if not (root / 'frontend/package.json').is_file():
        raise ValueError('Run from the Reservix-v2 project root.')
    planned = []
    for name, transform in [('PwaControls.jsx', controls), ('RequiredUpdateDialog.test.jsx', tests)]:
        path = base / name
        original = path.read_text(encoding='utf-8')
        updated = transform(original)
        if updated != original:
            planned.append((path, updated))
            print('Update:', path.relative_to(root))
        else:
            print('Already installed:', path.relative_to(root))
    if args.check:
        print('Check passed. No files changed.')
        return
    if not planned:
        print('Nothing to change.')
        return
    backup = root / '.reservix-install-backups' / ('pwa-browser-fix-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    for path, _ in planned:
        saved = backup / path.relative_to(root)
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, saved)
    try:
        for path, updated in planned:
            path.write_text(updated, encoding='utf-8')
    except OSError:
        for path, _ in planned:
            shutil.copy2(backup / path.relative_to(root), path)
        raise
    print('Installed. Backups:', backup.relative_to(root))
    print('Run frontend tests and npm run build.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        print('Stopped:', exc, file=sys.stderr)
        sys.exit(1)
