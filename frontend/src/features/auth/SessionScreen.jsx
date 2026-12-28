import {useState} from 'react';
import {AuthLayout} from './AuthPage';
import {authApi} from './authApi';
import styles from './SessionScreen.module.css';

export function SessionStatus({error, retry}) {
  return <AuthLayout><div className={styles.status} role={error ? 'alert' : 'status'}>
    <h2 className={styles.title}>{error ? 'Veza nije dostupna' : 'Provjera prijave…'}</h2>
    <p className={styles.text}>{error || 'Provjeravamo vašu postojeću sesiju.'}</p>
    {error && <button className={styles.action} onClick={retry}>Pokušaj ponovno</button>}
  </div></AuthLayout>;
}

export function SessionScreen({user, onLogout}) {
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const role = user.is_super_admin ? 'Superadmin' : user.memberships.some(m=>m.role==='owner') ? 'Owner' : user.memberships.some(m=>m.role==='employee') ? 'Employee' : 'Bez dodijeljene uloge';
  async function logout() {
    if (busy) return;
    setBusy(true); setError('');
    try { await authApi.logout(); onLogout(); }
    catch (err) { setError(err.message || 'Odjava nije uspjela.'); }
    finally { setBusy(false); }
  }
  return <AuthLayout><div className={styles.status}>
    <span className={styles.role}>{role}</span>
    <h2 className={styles.title}>Uspješna prijava.</h2>
    <p className={styles.text}>{user.full_name || user.email}</p>
    <p className={styles.text}>{role === 'Bez dodijeljene uloge' ? 'Obratite se administratoru za pristup salonu.' : 'Novi admin panel je u pripremi. Vaša sesija je aktivna.'}</p>
    {error && <p className={styles.error} role="alert">{error}</p>}
    <button className={styles.action} type="button" disabled={busy} onClick={logout}>{busy ? 'Odjava…' : 'Odjavi se'}</button>
  </div></AuthLayout>;
}
