import {useEffect, useId, useRef, useState} from 'react';
import {NavLink, useLocation} from 'react-router-dom';
import AdminIcon from './AdminIcon';
import styles from './MobileNavigation.module.css';

const primaryIds = ['dashboard', 'calendar', 'working-hours'];
const platformIds = ['dashboard', 'tenants', 'accounts', 'channels'];
const platformLabels = {dashboard:'Pregled', tenants:'Saloni', accounts:'Računi', channels:'Kanali'};
const query = '(max-width: 800px)';

export function useMobileNavigation() {
  const [mobile, setMobile] = useState(() => Boolean(window.matchMedia?.(query)?.matches));
  useEffect(() => {
    const media = window.matchMedia?.(query);
    if (!media) return;
    const sync = () => setMobile(media.matches);
    sync();
    if (media.addEventListener) media.addEventListener('change', sync);
    else media.addListener?.(sync);
    return () => {
      if (media.removeEventListener) media.removeEventListener('change', sync);
      else media.removeListener?.(sync);
    };
  }, []);
  return mobile;
}

function MoreSheet({items, id, onClose, onLogout, busy, pathFor}) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
    return () => {
      if (typeof dialog.close === 'function' && dialog.open) dialog.close();
      else dialog.removeAttribute('open');
      if (previous?.isConnected) previous.focus();
    };
  }, []);
  return <dialog ref={ref} id={id} className={styles.sheet} aria-labelledby={`${id}-title`}
    onCancel={event => {event.preventDefault(); onClose();}}
    onClick={event => {if (event.target === event.currentTarget) onClose();}}>
    <div className={styles.sheetContent}>
      <div className={styles.sheetHeader}>
        <h2 id={`${id}-title`}>Više</h2>
        <button type="button" className={styles.close} aria-label="Zatvori izbornik" onClick={onClose}>×</button>
      </div>
      <nav className={styles.moreList} aria-label="Dodatna navigacija">
        {items.map(item => <NavLink end key={item.id} to={pathFor(item.id)}
          className={({isActive}) => `${styles.moreLink} ${isActive ? styles.selected : ''}`} onClick={onClose}>
          <AdminIcon name={item.icon}/><span>{item.label}</span><AdminIcon name="arrow"/>
        </NavLink>)}
      </nav>
      <button type="button" className={styles.logout} disabled={busy} onClick={() => {onClose(); onLogout();}}>
        <AdminIcon name="logout"/><span>{busy ? 'Odjava…' : 'Odjavi se'}</span>
      </button>
    </div>
  </dialog>;
}

export default function MobileNavigation({menu, role, onLogout, busy}) {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const id = useId();
  const platform = role === 'superadmin';
  const hasMore = platform || role === 'owner';
  const pathFor = itemId => platform ? `/superadmin/${itemId}` : `/${itemId}`;
  const ids = platform ? platformIds : role === 'employee' ? [...primaryIds, 'profile'] : primaryIds;
  const primary = ids.map(id => menu.find(item => item.id === id)).filter(Boolean);
  const more = hasMore ? menu.filter(item => !ids.includes(item.id)) : [];
  const moreActive = more.some(item => location.pathname.replace(/\/$/, '') === pathFor(item.id));
  useEffect(() => {setOpen(false);}, [location.key, role]);
  return <>
    <nav className={`${styles.bar} ${platform ? styles.platformBar : ''}`} aria-label={platform ? "Mobilna Superadmin navigacija" : "Mobilna navigacija"}>
      {primary.map(item => <NavLink end key={item.id} to={pathFor(item.id)} aria-label={platform ? item.label : undefined}
        className={({isActive}) => `${styles.tab} ${isActive ? styles.selected : ''}`}>
        <AdminIcon name={item.icon}/><span>{platform ? (platformLabels[item.id] || item.label) : item.id === 'profile' ? 'Profil' : item.label}</span>
      </NavLink>)}
      {hasMore && more.length > 0 && <button type="button" className={`${styles.tab} ${moreActive || open ? styles.selected : ''}`}
        aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(value => !value)}>
        <svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
        <span>Više</span>
      </button>}
    </nav>
    {open && hasMore && <MoreSheet id={id} items={more} busy={busy} pathFor={pathFor} onLogout={onLogout} onClose={() => setOpen(false)}/>}
  </>;
}
