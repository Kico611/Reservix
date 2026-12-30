import {useEffect, useRef, useState} from 'react';
import styles from './PwaControls.module.css';

const standalone = () => Boolean(window.matchMedia?.('(display-mode: standalone)')?.matches || navigator.standalone);
const appleMobile = () => /iPad|iPhone|iPod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

export default function PwaControls({enabled = import.meta.env.PROD} = {}) {
  const [online, setOnline] = useState(() => navigator.onLine !== false);
  const [installed, setInstalled] = useState(standalone);
  const [prompt, setPrompt] = useState(null);
  const [instructions, setInstructions] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [updateReady, setUpdateReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const update = useRef(null);
  const installing = useRef(false);
  const updating = useRef(false);

  useEffect(() => {
    if (!enabled) return;
    const display = window.matchMedia?.('(display-mode: standalone)');
    const sync = () => setInstalled(standalone());
    const network = () => setOnline(navigator.onLine !== false);
    const capture = event => {event.preventDefault(); setPrompt(event); setHidden(false);};
    const didInstall = () => {setInstalled(true); setPrompt(null); setInstructions(false);};
    window.addEventListener('online', network);
    window.addEventListener('offline', network);
    window.addEventListener('beforeinstallprompt', capture);
    window.addEventListener('appinstalled', didInstall);
    display?.addEventListener?.('change', sync);
    network(); sync();
    return () => {
      window.removeEventListener('online', network);
      window.removeEventListener('offline', network);
      window.removeEventListener('beforeinstallprompt', capture);
      window.removeEventListener('appinstalled', didInstall);
      display?.removeEventListener?.('change', sync);
    };
  }, [enabled]);

  useEffect(() => {
    // No service worker during vite dev or unit tests.
    if (!enabled || !import.meta.env.PROD || !window.isSecureContext || !('serviceWorker' in navigator)) return;
    let live = true;
    let registration;
    const check = () => {
      if (navigator.onLine !== false && document.visibilityState === 'visible') registration?.update().catch(() => {});
    };
    import('virtual:pwa-register').then(({registerSW}) => {
      if (!live) return;
      update.current = registerSW({
        immediate: true,
        onRegisteredSW(_url, value) {if (live) registration = value;},
        onNeedRefresh() {if (live) setUpdateReady(true);},
        onRegisterError(error) {console.warn('Reservix PWA registration failed', error);},
      });
    }).catch(error => console.warn('Reservix PWA registration failed', error));
    window.addEventListener('focus', check);
    window.addEventListener('online', check);
    document.addEventListener('visibilitychange', check);
    const timer = window.setInterval(check, 60 * 60 * 1000);
    return () => {
      live = false;
      window.removeEventListener('focus', check);
      window.removeEventListener('online', check);
      document.removeEventListener('visibilitychange', check);
      window.clearInterval(timer);
    };
  }, [enabled]);

  async function install() {
    if (installing.current) return;
    if (!prompt) {setInstructions(value => !value); return;}
    installing.current = true;
    const event = prompt;
    setPrompt(null);
    setMessage('');
    try {
      await event.prompt();
      const result = await event.userChoice;
      if (result?.outcome === 'accepted') {setHidden(true); setInstructions(false);}
    } catch {
      setInstructions(true);
    } finally {installing.current = false;}
  }

  async function applyUpdate() {
    if (!update.current || updating.current || !online || document.querySelector('dialog[open]')) return;
    updating.current = true;
    setBusy(true); setMessage('');
    try {
      // Explicit user action only. Other tabs may also reload on activation.
      await update.current(true);
      // A successful update normally reloads this window. If it does not,
      // leave the user a way to retry rather than trapping them in busy state.
    } catch {
      setMessage('Ažuriranje nije uspjelo. Pokušajte ponovno nakon spremanja promjena.');
    } finally {updating.current = false; setBusy(false);}
  }

  if (!enabled) return null;
  const showInstall = online && !installed && !hidden;
  if (!showInstall && online && !updateReady && !message) return null;
  return <section className={styles.bar} aria-label="Reservix aplikacija">
    {!online && <p className={styles.offline} role="status">Nema internetske veze. Za pregled i promjene rezervacija potrebna je veza s poslužiteljem. Ne ponavljajte spremanje dok ne provjerite stanje.</p>}
    {updateReady && <div className={styles.line}>
      <div className={styles.copy}><strong>Nova verzija Reservixa je spremna.</strong><span>Prije ažuriranja spremite izmjene u svim otvorenim prozorima. Aplikacija se može ponovno učitati.</span></div>
      <button type="button" className={styles.primary} disabled={!online || busy} onClick={applyUpdate}>{busy ? 'Ažuriranje…' : 'Ažuriraj aplikaciju'}</button>
    </div>}
    {showInstall && <div className={styles.line}>
      <div className={styles.copy}><strong>Reservix na početnom zaslonu</strong><span>Otvorite aplikaciju bez adresne trake preglednika.</span></div>
      <div className={styles.actions}><button type="button" className={styles.primary} onClick={install}>{prompt ? 'Instaliraj Reservix' : 'Kako instalirati?'}</button><button type="button" className={styles.dismiss} aria-label="Sakrij upute za instalaciju" onClick={() => {setHidden(true);setInstructions(false);}}>×</button></div>
    </div>}
    {showInstall && instructions && <div className={styles.instructions}>
      {appleMobile() ? <p>Otvorite Reservix u Safariju, dodirnite Dijeli, zatim Dodaj na početni zaslon (Add to Home Screen) i Dodaj. Ako se prikaže opcija Otvori kao web-aplikaciju, uključite je.</p> : <p>U Chromeu ili Edgeu otvorite izbornik preglednika i potražite Instaliraj aplikaciju ili Dodaj na početni zaslon. Dostupnost ovisi o pregledniku i sigurnoj HTTPS vezi. Na macOS-u Safari može nuditi Dodaj u Dock.</p>}
    </div>}
    {message && <p role="alert" className={styles.offline}>{message}</p>}
  </section>;
}
