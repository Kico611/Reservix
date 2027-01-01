import {useEffect, useRef, useState} from 'react';
import {Navigate, NavLink, Route, Routes, useLocation, useNavigate} from 'react-router-dom';
import {authApi} from '../features/auth/authApi';
import brand from '../features/auth/reservix-logo.svg';
import {loadWorkspaces} from '../features/workspace/workspaceApi';
import {navigationFor, selectWorkspace, workspaceKey, roleFor, roleLabel} from '../features/workspace/workspacePolicy';
import {WorkspaceContext, useWorkspace} from '../features/workspace/WorkspaceContext';
import AdminIcon from './AdminIcon';
import SuperadminLayout from './SuperadminLayout';
import MobileNavigation, {useMobileNavigation} from './MobileNavigation';
import DashboardPage from '../features/dashboard/DashboardPage';
import CalendarPage from '../features/calendar/CalendarPage';
import EmployeesPage from '../features/employees/EmployeesPage';
import SettingsPage from '../features/settings/SettingsPage';
import ProfilePage from '../features/settings/ProfilePage';
import AnalyticsPage from '../features/analytics/AnalyticsPage';
import CustomersPage from '../features/customers/CustomersPage';
import WorkingHoursPage from '../features/workingHours/WorkingHoursPage';
import ServicesPage from '../features/services/ServicesPage';
import styles from './AdminLayout.module.css';

function Section({item}) {
  const {user, role, workspace} = useWorkspace();
  if (item.id === 'dashboard' && workspace && (role === 'owner' || role === 'employee')) return <DashboardPage key={workspaceKey(workspace)}/>;
  if (workspace && (role === 'owner' || role === 'employee') && item.id === 'calendar') return <CalendarPage key={workspaceKey(workspace)}/>;
  if (item.id === 'employees' && workspace && role === 'owner') return <EmployeesPage key={workspaceKey(workspace)}/>;
  if (item.id === 'analytics' && workspace && role === 'owner') return <AnalyticsPage key={workspaceKey(workspace)}/>;
  if (item.id === 'customers' && workspace && role === 'owner') return <CustomersPage key={workspaceKey(workspace)}/>;
  if (item.id === 'working-hours' && workspace && (role === 'owner' || role === 'employee')) return <WorkingHoursPage key={workspaceKey(workspace)}/>;
  if (item.id === 'services' && workspace && role === 'owner') return <ServicesPage key={workspaceKey(workspace)}/>;
  if (item.id === 'settings' && workspace && role === 'owner') return <SettingsPage key={workspaceKey(workspace)}/>;
  if (item.id === 'profile') return <ProfilePage/>;
  return <section className={styles.panel}>
    <div className={styles.featureIcon}><AdminIcon name={item.icon}/></div>
    <span className={styles.eyebrow}>{item.id === 'dashboard' ? 'RADNI PROSTOR' : 'U IZRADI'}</span>
    <h2 className={styles.panelTitle}>{item.id === 'dashboard' ? `Dobro došli, ${user.full_name || user.email || 'korisniče'}.` : item.label}</h2>
    <p className={styles.muted}>{workspace ? `${workspace.salon_name} · ${roleLabel(role)}` : 'Reservix platforma'}</p>
    <p className={styles.muted}>{item.description} Ovaj modul još nije povezan s poslovnim podacima.</p>
  </section>;
}

export default function AdminLayout({user, onLogout}) {
  const navigate = useNavigate();
  const {pathname} = useLocation();
  const mobileViewport = useMobileNavigation();
  const [directory,setDirectory] = useState(null);
  const [selected,setSelected] = useState('');
  const [error,setError] = useState('');
  const [retry,setRetry] = useState(0);
  const [busy,setBusy] = useState(false);
  const [logoutError,setLogoutError] = useState('');
  const logoutLock = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    loadWorkspaces(controller.signal).then(value => {
      if (!controller.signal.aborted) {setDirectory(value); setError('');}
    }).catch(err => {
      if (controller.signal.aborted) return;
      if (err.status === 401) {onLogout(); return;}
      setDirectory(null); setError(err.message);
    });
    return () => controller.abort();
  }, [user.id,retry,onLogout]);
  async function logout() {
    if (logoutLock.current) return;
    logoutLock.current = true; setBusy(true); setLogoutError('');
    try {await authApi.logout(); onLogout();}
    catch (err) {setLogoutError(err.message || 'Odjava nije uspjela.');}
    finally {logoutLock.current = false; setBusy(false);}
  }
  const workspace = directory ? selectWorkspace(directory, selected) : null;
  const role = directory ? roleFor(directory, workspace) : 'unassigned';
  // Wait for the server-confirmed platform role. The router hook belongs to
  // this persistent layout, rather than a Navigate mounted with the child.
  const platformEntry = Boolean(directory && role === 'superadmin' &&
    (pathname === '/' || /^\/superadmin\/*$/.test(pathname)));
  useEffect(() => {
    if (platformEntry) navigate('/superadmin/dashboard', {replace:true});
  }, [platformEntry, navigate]);
  const menu = directory ? navigationFor(role) : [];
  const mobileNav = mobileViewport && (role === 'owner' || role === 'employee');
  const home = role === 'unassigned' ? '/profile' : '/dashboard';
  const refresh = () => {setDirectory(null);setError('');setRetry(n=>n+1);};
  if (directory && role === 'superadmin') {
    if (platformEntry) return <div role="status">Učitavanje platforme…</div>;
    return <SuperadminLayout user={user} refresh={refresh} onLogout={onLogout}
      logout={logout} busy={busy} logoutError={logoutError}/>;
  }
  return <div className={`${styles.shell} ${mobileNav ? styles.mobileShell : ''}`}>
    <aside className={styles.sidebar}>
      <div className={styles.brand}><img src={brand} alt="Reservix"/><span className={styles.brandCaption}>UPRAVLJAČKA PLOČA</span></div>
      {directory && (role === 'superadmin' || !workspace || directory.workspaces.length > 1) && <div className={styles.scope}>
        <span className={styles.scopeLabel}>{role === 'superadmin' ? 'PLATFORMA' : 'RADNI PROSTOR'}</span>
        {workspace ? <select className={styles.scopeSelect} aria-label="Odaberi salon" value={workspaceKey(workspace)} onChange={event=>{setSelected(event.target.value);navigate('/dashboard',{replace:true});}}>
          {directory.workspaces.map(w=><option key={workspaceKey(w)} value={workspaceKey(w)}>{w.tenant_name} · {w.salon_name}{w.employee_name ? ` · ${w.employee_name}` : ''}</option>)}
        </select> : <span className={styles.scopeName}>{role === 'superadmin' ? 'Reservix platforma' : 'Nema dodijeljenog salona'}</span>}
        <span className={styles.scopeRole}>{roleLabel(role)}</span>
      </div>}
      {directory && !mobileNav && <nav className={styles.nav} aria-label="Glavna navigacija">
        {menu.map(item=><NavLink key={item.id} to={`/${item.id}`} className={({isActive})=>`${styles.navLink} ${isActive ? styles.active : ''}`}><AdminIcon name={item.icon}/><span>{item.label}</span></NavLink>)}
      </nav>}
      <div className={styles.sidebarFooter}>Reservix · v2</div>
    </aside>
    <div className={styles.body}>
      <header className={styles.header}>
        <div className={styles.headerInfo}><span className={styles.eyebrow}>RESERVIX / {directory ? roleLabel(role) : 'PRISTUP'}</span><strong className={styles.headerName}>{workspace?.salon_name || (role === 'superadmin' ? 'Platforma' : 'Moj račun')}</strong></div>
        <div className={styles.headerActions}><div className={styles.identity}><span className={styles.avatar} aria-hidden="true">{(user.full_name || user.email || '?').slice(0,1).toUpperCase()}</span><span className={styles.identityText}>{user.full_name || user.email}</span></div>{!(mobileNav && role === 'owner') && <button className={styles.logout} type="button" disabled={busy} onClick={logout}><AdminIcon name="logout"/><span>{busy ? 'Odjava…' : 'Odjavi se'}</span></button>}</div>
      </header>
      <main className={styles.main}>
        {logoutError && <p className={styles.error} role="alert">{logoutError}</p>}
        {!directory ? <section className={styles.panel} role={error ? 'alert' : 'status'}><h1 className={styles.panelTitle}>{error ? 'Pristup nije dostupan' : 'Učitavanje radnog prostora…'}</h1>{error && <><p className={styles.muted}>{error}</p><button className={styles.primary} type="button" onClick={refresh}>Pokušaj ponovno</button></>}</section> : <WorkspaceContext.Provider value={{user,workspace,role,refresh,onLogout}}>
          {role === 'unassigned' && <p className={styles.notice} role="status">Vaš račun nema aktivan pristup salonu. Obratite se administratoru.</p>}
          <Routes><Route index element={<Navigate to={home} replace/>}/>{menu.map(item=><Route key={item.id} path={item.id} element={<><div className={styles.pageHeader}><h1 className={styles.pageTitle}>{item.label}</h1><p className={styles.muted}>{item.description}</p></div><Section item={item}/></>}/>)}{workspace && (role === 'owner' || role === 'employee') && <Route path="appointments" element={<Navigate to="/calendar?view=list" replace/>}/>}<Route path="*" element={<Navigate to={home} replace/>}/></Routes>
        </WorkspaceContext.Provider>}
      </main>
    </div>
    {directory && mobileNav && <MobileNavigation menu={menu} role={role} busy={busy} onLogout={logout}/>}
  </div>;
}
