"""Mobile-only polish for Reservix Superadmin, after Phase 4C.2. No backend changes."""
from pathlib import Path
import argparse
import sys


def replace(s, old, new, name):
    if s.count(new) == 1:
        return s
    if s.count(old) != 1:
        raise ValueError(f'{name}: expected exactly one anchor {old[:100]!r}')
    return s.replace(old, new, 1)


def append(s, marker, block, name):
    if marker in s:
        if block not in s:
            raise ValueError(f'{name}: existing mobile CSS was customized; refusing to overwrite')
        return s
    return s.rstrip() + '\n\n' + block + '\n'


def mobile_nav(s):
    name = 'MobileNavigation.jsx'
    # Only platform route/labels are new; Owner and Employee keep their exact existing behavior.
    for old, new in [
        ("const primaryIds = ['dashboard', 'calendar', 'working-hours'];", "const primaryIds = ['dashboard', 'calendar', 'working-hours'];\nconst platformIds = ['dashboard', 'tenants', 'accounts', 'channels'];\nconst platformLabels = {dashboard:'Pregled', tenants:'Saloni', accounts:'Računi', channels:'Kanali'};"),
        ('function MoreSheet({items, id, onClose, onLogout, busy})', 'function MoreSheet({items, id, onClose, onLogout, busy, pathFor})'),
        ('{items.map(item => <NavLink end key={item.id} to={`/${item.id}`}', '{items.map(item => <NavLink end key={item.id} to={pathFor(item.id)}'),
        ("  const ids = role === 'employee' ? [...primaryIds, 'profile'] : primaryIds;", "  const platform = role === 'superadmin';\n  const hasMore = platform || role === 'owner';\n  const pathFor = itemId => platform ? `/superadmin/${itemId}` : `/${itemId}`;\n  const ids = platform ? platformIds : role === 'employee' ? [...primaryIds, 'profile'] : primaryIds;"),
        ("  const more = role === 'owner' ? menu.filter(item => !ids.includes(item.id)) : [];", "  const more = hasMore ? menu.filter(item => !ids.includes(item.id)) : [];"),
        ("  const moreActive = more.some(item => location.pathname.replace(/\\/$/, '') === `/${item.id}`);", "  const moreActive = more.some(item => location.pathname.replace(/\\/$/, '') === pathFor(item.id));"),
        ('<nav className={styles.bar} aria-label="Mobilna navigacija">', '<nav className={`${styles.bar} ${platform ? styles.platformBar : \'\'}`} aria-label={platform ? "Mobilna Superadmin navigacija" : "Mobilna navigacija"}>'),
        ('{primary.map(item => <NavLink end key={item.id} to={`/${item.id}`}', '{primary.map(item => <NavLink end key={item.id} to={pathFor(item.id)} aria-label={platform ? item.label : undefined}'),
        ("<span>{item.id === 'profile' ? 'Profil' : item.label}</span>", "<span>{platform ? (platformLabels[item.id] || item.label) : item.id === 'profile' ? 'Profil' : item.label}</span>"),
        ("{role === 'owner' && more.length > 0", "{hasMore && more.length > 0"),
        ("{open && role === 'owner' && <MoreSheet id={id} items={more} busy={busy} onLogout={onLogout} onClose={() => setOpen(false)}/>}", "{open && hasMore && <MoreSheet id={id} items={more} busy={busy} pathFor={pathFor} onLogout={onLogout} onClose={() => setOpen(false)}/>}")
    ]:
        s = replace(s, old, new, name)
    return s


def layout(s):
    name = 'SuperadminLayout.jsx'
    for old, new in [
        ("import AdminIcon from './AdminIcon';", "import AdminIcon from './AdminIcon';\nimport MobileNavigation, {useMobileNavigation} from './MobileNavigation';"),
        ("  const menu = navigationFor('superadmin');", "  const mobile = useMobileNavigation();\n  const menu = navigationFor('superadmin');"),
        ('<div className={`${shared.shell} ${styles.platform}`}>', '<div className={`${shared.shell} ${styles.platform} ${mobile ? `${shared.mobileShell} ${styles.mobilePlatform}` : \'\'}`}>'),
        ('        <div className={shared.scope}>', '        {!mobile && <div className={shared.scope}>'),
        ('        </div>\n        <nav className={styles.navigation}', '        </div>}\n        {!mobile && <nav className={styles.navigation}'),
        ('        </nav>\n        <div className={shared.sidebarFooter}', '        </nav>}\n        <div className={shared.sidebarFooter}'),
        ('<button className={shared.logout} type="button" disabled={busy} onClick={logout}><AdminIcon name="logout"/><span>{busy ? \'Odjava…\' : \'Odjavi se\'}</span></button>', '{!mobile && <button className={shared.logout} type="button" disabled={busy} onClick={logout}><AdminIcon name="logout"/><span>{busy ? \'Odjava…\' : \'Odjavi se\'}</span></button>}'),
        ('        </main>\n      </div>\n    </div>\n  </WorkspaceContext.Provider>;', '        </main>\n      </div>\n      {mobile && <MobileNavigation menu={menu} role="superadmin" busy={busy} onLogout={logout}/>}\n    </div>\n  </WorkspaceContext.Provider>;'),
    ]:
        s = replace(s, old, new, name)
    return s


def channels(s):
    name = 'ChannelsPage.jsx'
    if 'function RuntimeStatus(' not in s or 'function Diagnostics(' not in s:
        raise ValueError('Phase 4C.2 is required')
    for old, new in [
        ('return <div className={styles.page}><section className={styles.panel}>', 'return <div className={`${styles.page} ${ui.mobilePage}`}><section className={`${styles.panel} ${ui.channelPanel}`}>'),
        ('<div className={styles.heading}><div><h2>Pregled WhatsApp kanala', '<div className={`${styles.heading} ${ui.toolbar}`}><div><h2>Pregled WhatsApp kanala'),
        ('<div className={styles.filters}><label>Pretraži', '<div className={`${styles.filters} ${ui.channelFilters}`}><label>Pretraži'),
        ('<dialog ref={dialog} className={styles.dialog}', '<dialog ref={dialog} className={`${styles.dialog} ${ui.channelDialog}`}'),
    ]:
        s = replace(s, old, new, name)
    # The long environment names are still accessible, but collapsed initially.
    s = replace(s, '<details className={ui.setup} open>', '<details className={ui.setup}>', name)
    return s

NAV_CSS = '''/* Reservix Superadmin five-tab mobile bar */
.platformBar { grid-template-columns:repeat(5,minmax(0,1fr)); }
@media (max-width:380px) {
  .platformBar { gap:2px; padding-left:max(4px,env(safe-area-inset-left)); padding-right:max(4px,env(safe-area-inset-right)); }
  .platformBar .tab { font-size:10px; padding-inline:1px; }
  .platformBar .tab svg { width:21px; height:21px; }
}'''

LAYOUT_CSS = '''/* Reservix Superadmin mobile bottom navigation */
@media(max-width:800px) {
  .mobilePlatform { grid-template-columns:minmax(0,1fr); grid-template-rows:auto 1fr; }
  .mobilePlatform > aside { padding:12px max(14px,env(safe-area-inset-right)) 12px max(14px,env(safe-area-inset-left)); gap:0; }
  .mobilePlatform > aside img { width:116px; }
  .mobilePlatform header { min-height:54px; padding:9px 14px; }
  .mobilePlatform main { min-width:0; padding:16px max(12px,env(safe-area-inset-right)) calc(104px + env(safe-area-inset-bottom,0px)) max(12px,env(safe-area-inset-left)); gap:14px; }
  .mobilePlatform main > * { min-width:0; }
  .mobilePlatform main h1 { line-height:1.2; }
  .mobilePlatform .quickLinks { gap:10px; }
  .mobilePlatform .quickLink { padding:14px; gap:8px; }
}'''

CHANNEL_CSS = '''/* Reservix channel management mobile refinement */
@media(max-width:800px) {
  .mobilePage.mobilePage { gap:12px; width:100%; min-width:0; }
  .channelPanel.channelPanel { padding:0; gap:14px; background:transparent; border:0; border-radius:0; min-width:0; }
  .toolbar.toolbar { display:grid; grid-template-columns:minmax(0,1fr); align-items:start; gap:12px; }
  .toolbar h2 { font-size:19px; line-height:1.35; }
  .toolbar > div:last-child { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:8px; width:100%; }
  .channelFilters.channelFilters { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; align-items:end; }
  .channelFilters label:first-child { grid-column:1/-1; min-width:0; }
  .channelFilters label { min-width:0; }
  .channelFilters input,.channelFilters select { width:100%; min-width:0; }
  .summary { grid-template-columns:repeat(3,minmax(0,1fr)); gap:6px; }
  .metric { padding:10px 8px; gap:6px; align-content:start; }
  .metric span { font-size:11px; line-height:1.35; overflow-wrap:anywhere; }
  .metric strong { font-size:23px; }
  .channelGrid { grid-template-columns:minmax(0,1fr); gap:12px; }
  .channelCard { padding:14px; gap:14px; }
  .channelHead { display:grid; grid-template-columns:36px minmax(0,1fr); align-items:start; gap:8px 10px; }
  .channelIcon { width:36px; height:36px; border-radius:10px; }
  .channelHead .identity { min-width:0; gap:5px; }
  .identity h3 { font-size:16px; overflow-wrap:anywhere; }
  .identity .phone { font-size:13px; overflow-wrap:anywhere; }
  .channelHead > .state { grid-column:2; justify-self:start; max-width:100%; white-space:normal; }
  .tag { font-size:11px; padding:3px 6px; max-width:100%; overflow-wrap:anywhere; }
  .section { gap:9px; padding-top:12px; }
  .sectionHeading { font-size:14px; }
  .salonRow { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:8px; align-items:start; }
  .salonRow .state { white-space:normal; }
  .cardActions { display:grid; grid-template-columns:minmax(0,1fr); }
  .cardActions button { min-width:0; min-height:44px; width:100%; white-space:normal; }
  .runtime { padding:12px; min-width:0; }
  .runtime .state { max-width:100%; white-space:normal; overflow-wrap:anywhere; }
  .diagnostic { gap:10px; }
  .checkHeader { padding:12px; gap:6px; }
  .checkHeader strong { flex:1 1 100%; font-size:14px; }
  .checkGroup h4 { font-size:11px; line-height:1.4; }
  .checkRow { display:grid; grid-template-columns:minmax(0,1.1fr) minmax(0,.9fr); align-items:center; gap:8px; padding:10px 0; }
  .checkRow > span { min-width:0; }
  .result { max-width:100%; justify-self:end; font-size:11px; line-height:1.4; overflow-wrap:anywhere; white-space:normal; }
  .note { font-size:12px; padding:10px; }
  .setup { padding:10px; }
  .setupBody { min-width:0; }
  .setupBody code { font-size:11px; overflow-wrap:anywhere; word-break:break-word; }
  .channelDialog.channelDialog { position:fixed; inset:auto 0 0; margin:0 auto; width:100%; max-width:min(520px,100%); max-height:88vh; max-height:88dvh; border-radius:18px 18px 0 0; border-bottom:0; padding:18px max(14px,env(safe-area-inset-right)) calc(18px + env(safe-area-inset-bottom,0px)) max(14px,env(safe-area-inset-left)); overscroll-behavior:contain; }
  .channelDialog h2 { font-size:20px; line-height:1.3; }
  .channelDialog form { min-width:0; }
  .channelDialog form > div:last-child { display:grid; grid-template-columns:minmax(0,1fr); gap:8px; }
  .channelDialog form > div:last-child button { width:100%; min-height:46px; white-space:normal; }
}
@media(max-width:360px) {
  .channelCard { padding:11px; }
  .metric { padding:8px 6px; }
  .checkRow { grid-template-columns:minmax(0,1fr); gap:5px; }
  .result { justify-self:start; text-align:left; }
}'''

TESTS = '''import {afterEach,describe,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,within} from '@testing-library/react';
import {MemoryRouter,useLocation} from 'react-router-dom';
import {navigationFor} from '../features/workspace/workspacePolicy';
import MobileNavigation from './MobileNavigation';
import SuperadminLayout from './SuperadminLayout';

vi.mock('../features/superadmin/SalonsPage',()=>({default:()=> <div>Saloni test</div>}));
vi.mock('../features/superadmin/ChannelsPage',()=>({default:()=> <div>Kanali test</div>}));
vi.mock('../features/superadmin/AccountsPage',()=>({default:()=> <div>Računi test</div>}));
vi.mock('../features/settings/ProfilePage',()=>({default:()=> <div>Profil test</div>}));
afterEach(()=>{cleanup();vi.unstubAllGlobals();});
function Location(){return <output aria-label="Mobilna ruta">{useLocation().pathname}</output>;}
function show(path='/superadmin/channels'){
  const logout=vi.fn();
  render(<MemoryRouter initialEntries={[path]}><MobileNavigation menu={navigationFor('superadmin')} role="superadmin" busy={false} onLogout={logout}/><Location/></MemoryRouter>);
  return logout;
}
describe('Superadmin mobile navigation',()=>{
  it('uses only platform paths for the four primary tabs',()=>{
    show();const nav=screen.getByRole('navigation',{name:'Mobilna Superadmin navigacija'});
    const links=within(nav).getAllByRole('link');
    expect(links.map(link=>link.getAttribute('href'))).toEqual(['/superadmin/dashboard','/superadmin/tenants','/superadmin/accounts','/superadmin/channels']);
    expect(within(nav).getByRole('link',{name:'WhatsApp kanali'}).getAttribute('aria-current')).toBe('page');
    fireEvent.click(within(nav).getByRole('link',{name:'Saloni'}));
    expect(screen.getByLabelText('Mobilna ruta').textContent).toBe('/superadmin/tenants');
  });
  it('shows remaining modules and closes after navigation',()=>{
    show();fireEvent.click(screen.getByRole('button',{name:'Više'}));
    const sheet=screen.getByRole('dialog',{name:'Više'});
    for(const name of ['Monitoring','Outbox','Incidenti','Održavanje','Audit log','Moj profil']) expect(within(sheet).getByRole('link',{name})).toBeTruthy();
    expect(within(sheet).queryByRole('link',{name:'Kalendar'})).toBeNull();
    fireEvent.click(within(sheet).getByRole('link',{name:'Outbox'}));
    expect(screen.getByLabelText('Mobilna ruta').textContent).toBe('/superadmin/outbox');
    expect(screen.queryByRole('dialog')).toBeNull();
  });
  it('delegates logout to the existing callback',()=>{
    const logout=show();fireEvent.click(screen.getByRole('button',{name:'Više'}));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button',{name:'Odjavi se'}));
    expect(logout).toHaveBeenCalledTimes(1);expect(screen.queryByRole('dialog')).toBeNull();
  });
  it.each([true,false])('renders the correct navigation for mobile=%s',(mobile)=>{
    vi.stubGlobal('matchMedia',vi.fn(()=>({matches:mobile,addEventListener:vi.fn(),removeEventListener:vi.fn()})));
    render(<MemoryRouter initialEntries={['/superadmin/dashboard']}><SuperadminLayout user={{email:'test@example.com'}} refresh={vi.fn()} onLogout={vi.fn()} logout={vi.fn()} busy={false}/></MemoryRouter>);
    expect(screen.getByRole('heading',{name:'Pregled sustava',level:1})).toBeTruthy();
    expect(Boolean(screen.queryByRole('navigation',{name:'Mobilna Superadmin navigacija'}))).toBe(mobile);
    expect(Boolean(screen.queryByRole('navigation',{name:'Superadmin navigacija'}))).toBe(!mobile);
    expect(Boolean(screen.queryByRole('button',{name:'Odjavi se'}))).toBe(!mobile);
  });
});
'''


def prepare(root):
    layouts = root / 'frontend/src/layouts'
    feature = root / 'frontend/src/features/superadmin'
    plan = {}
    for path, fn in [(layouts/'MobileNavigation.jsx', mobile_nav), (layouts/'SuperadminLayout.jsx', layout), (feature/'ChannelsPage.jsx', channels),
                    (layouts/'MobileNavigation.module.css', lambda s: append(s, '/* Reservix Superadmin five-tab mobile bar */', NAV_CSS, 'MobileNavigation CSS')),
                    (layouts/'SuperadminLayout.module.css', lambda s: append(s, '/* Reservix Superadmin mobile bottom navigation */', LAYOUT_CSS, 'SuperadminLayout CSS')),
                    (feature/'ChannelsPage.module.css', lambda s: append(s, '/* Reservix channel management mobile refinement */', CHANNEL_CSS, 'ChannelsPage CSS'))]:
        raw = path.read_bytes(); old = raw.decode('utf-8'); sep = '\r\n' if '\r\n' in old else '\n'; old = old.replace('\r\n','\n')
        new = fn(old)
        if new != old: plan[path] = new.replace('\n',sep).encode('utf-8')
    path = layouts/'SuperadminMobileNavigation.test.jsx'
    if path.exists() and path.read_text(encoding='utf-8') != TESTS:
        raise ValueError('Existing mobile test has local changes; refusing to overwrite')
    if not path.exists(): plan[path] = TESTS.encode('utf-8')
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',default='.')
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args(); root=Path(args.root).resolve()
    try:
        plan = prepare(root)
        print('Check passed. Files to update:', len(plan))
        for path in plan: print(' ',path.relative_to(root))
        # Validate all anchors and backup conflicts even in --check mode.
        for path in plan:
            backup = path.with_name(path.name+'.superadmin-mobile.bak')
            if path.exists() and backup.exists() and backup.read_bytes()!=path.read_bytes():
                raise ValueError(f'Backup already exists for a different version: {backup.name}')
        if args.check: return
        for path in plan:
            backup = path.with_name(path.name+'.superadmin-mobile.bak')
            if path.exists() and not backup.exists(): backup.write_bytes(path.read_bytes())
        for path, content in plan.items(): path.write_bytes(content)
        print('Installed. Run frontend tests and build. Backend untouched.')
    except (OSError,UnicodeError,ValueError) as e:
        print('Stopped:',e,file=sys.stderr);sys.exit(1)

if __name__=='__main__': main()
