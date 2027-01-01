import {Navigate, NavLink, Route, Routes} from 'react-router-dom';
import brand from '../features/auth/reservix-logo.svg';
import ProfilePage from '../features/settings/ProfilePage';
import SalonsPage from '../features/superadmin/SalonsPage';
import AccountsPage from '../features/superadmin/AccountsPage';
import ChannelsPage from '../features/superadmin/ChannelsPage';
import {WorkspaceContext} from '../features/workspace/WorkspaceContext';
import {navigationFor} from '../features/workspace/workspacePolicy';
import AdminIcon from './AdminIcon';
import MobileNavigation, {useMobileNavigation} from './MobileNavigation';
import shared from './AdminLayout.module.css';
import styles from './SuperadminLayout.module.css';

const base = '/superadmin';
const groups = [
  {label: 'PLATFORMA', ids: ['dashboard', 'tenants', 'accounts', 'channels']},
  {label: 'SUSTAV', ids: ['monitoring', 'outbox', 'incidents', 'maintenance', 'audit']},
  {label: 'RAČUN', ids: ['profile']},
];
const onboarding = ['tenants', 'accounts', 'channels'];
const pathFor = id => `${base}/${id}`;

function Page({item, menu}) {
  return <>
    <div className={shared.pageHeader}>
      <h1 className={shared.pageTitle}>{item.label}</h1>
      <p className={shared.muted}>{item.description}</p>
    </div>
    {item.id === 'profile' ? <ProfilePage/> : item.id === 'tenants' ? <SalonsPage/> : item.id === 'accounts' ? <AccountsPage/> : item.id === 'channels' ? <ChannelsPage/> : item.id === 'dashboard' ? <>
      <section className={shared.panel}>
        <div className={shared.featureIcon}><AdminIcon name="dashboard"/></div>
        <h2 className={shared.panelTitle}>Upravljanje platformom</h2>
        <p className={shared.muted}>Pristup platformi je aktivan. Operativni podaci i administrativne funkcije bit će povezani u sljedećim fazama.</p>
      </section>
      <div className={styles.quickLinks} aria-label="Moduli za upravljanje platformom">
        {onboarding.map(id => menu.find(entry => entry.id === id)).filter(Boolean).map(entry =>
          <NavLink key={entry.id} to={pathFor(entry.id)} aria-label={`Otvori modul: ${entry.label}`} className={styles.quickLink}>
            <span className={shared.featureIcon}><AdminIcon name={entry.icon}/></span>
            <strong>{entry.label}</strong><span className={shared.muted}>{entry.description}</span>
            <span className={styles.pending}>{['tenants','accounts','channels'].includes(entry.id) ? 'Dostupno' : 'U pripremi'}</span>
          </NavLink>)}
      </div>
    </> : <section className={shared.panel}>
      <div className={shared.featureIcon}><AdminIcon name={item.icon}/></div>
      <span className={shared.eyebrow}>U PRIPREMI</span>
      <h2 className={shared.panelTitle}>Modul još nije dostupan</h2>
      <p className={shared.muted}>Ovdje će biti dostupne funkcije modula {item.label}. Trenutno nema aktivnih administrativnih akcija.</p>
    </section>}
  </>;
}

// Mounted only after the server workspace directory confirms superadmin access.
// All future mutations must independently enforce authorization on the backend.
export default function SuperadminLayout({user, refresh, onLogout, logout, busy, logoutError}) {
  const mobile = useMobileNavigation();
  const menu = navigationFor('superadmin');
  const menuById = new Map(menu.map(item => [item.id, item]));
  return <WorkspaceContext.Provider value={{user,workspace:null,role:'superadmin',refresh,onLogout}}>
    <div className={`${shared.shell} ${styles.platform} ${mobile ? `${shared.mobileShell} ${styles.mobilePlatform}` : ''}`}>
      <aside className={shared.sidebar}>
        <div className={shared.brand}><img src={brand} alt="Reservix"/><span className={shared.brandCaption}>SUPERADMIN</span></div>
        {!mobile && <div className={shared.scope}>
          <span className={shared.scopeLabel}>PLATFORMA</span>
          <span className={shared.scopeName}>Reservix platforma</span>
          <span className={shared.scopeRole}>Superadmin</span>
        </div>}
        {!mobile && <nav className={styles.navigation} aria-label="Superadmin navigacija">
          {groups.map(group => <div key={group.label} className={styles.group}>
            <span className={`${shared.scopeLabel} ${styles.groupLabel}`}>{group.label}</span>
            {group.ids.map(id => menuById.get(id)).filter(Boolean).map(item =>
              <NavLink key={item.id} end to={pathFor(item.id)} className={({isActive})=>`${shared.navLink} ${isActive ? shared.active : ''}`}>
                <AdminIcon name={item.icon}/><span>{item.label}</span>
              </NavLink>)}
          </div>)}
        </nav>}
        <div className={shared.sidebarFooter}>Reservix · v2</div>
      </aside>
      <div className={shared.body}>
        <header className={shared.header}>
          <div className={shared.headerInfo}><span className={shared.eyebrow}>RESERVIX / SUPERADMIN</span><strong className={shared.headerName}>Upravljanje platformom</strong></div>
          <div className={shared.headerActions}>
            <div className={shared.identity}><span className={shared.avatar} aria-hidden="true">{(user.full_name || user.email || '?').slice(0,1).toUpperCase()}</span><span className={shared.identityText}>{user.full_name || user.email}</span></div>
            {!mobile && <button className={shared.logout} type="button" disabled={busy} onClick={logout}><AdminIcon name="logout"/><span>{busy ? 'Odjava…' : 'Odjavi se'}</span></button>}
          </div>
        </header>
        <main className={shared.main}>
          {logoutError && <p className={shared.error} role="alert">{logoutError}</p>}
          <Routes>
            <Route index element={<Navigate to={pathFor('dashboard')} replace/>}/>
            <Route path="superadmin" element={<Navigate to={pathFor('dashboard')} replace/>}/>
            {menu.map(item => <Route key={item.id} path={`superadmin/${item.id}`} element={<Page item={item} menu={menu}/>}/>)}
            {menu.map(item => <Route key={`legacy-${item.id}`} path={item.id} element={<Navigate to={pathFor(item.id)} replace/>}/>)}
            <Route path="*" element={<Navigate to={pathFor('dashboard')} replace/>}/>
          </Routes>
        </main>
      </div>
      {mobile && <MobileNavigation menu={menu} role="superadmin" busy={busy} onLogout={logout}/>}
    </div>
  </WorkspaceContext.Provider>;
}
