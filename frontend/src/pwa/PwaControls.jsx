import {useEffect, useRef, useState} from 'react';
import styles from './PwaControls.module.css';
import {usePwaUpdate} from './usePwaUpdate';
import RequiredUpdateDialog from './RequiredUpdateDialog';
// Reservix required entry update v1

const standalone = () => Boolean(window.matchMedia?.('(display-mode: standalone)')?.matches || navigator.standalone);
const appleMobile = () => /iPad|iPhone|iPod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

export default function PwaControls({enabled = import.meta.env.PROD, mandatory = false, children} = {}) {
  const [online, setOnline] = useState(() => navigator.onLine !== false);
  const [installed, setInstalled] = useState(standalone);
  const [prompt, setPrompt] = useState(null);
  const [instructions, setInstructions] = useState(false);
  const [hidden, setHidden] = useState(false);
  // Reservix: standalone-only update UI v1
  const requireUpdate = enabled && installed && mandatory;
  const {status,message,check,apply}=usePwaUpdate(enabled,requireUpdate);
  const updateReady=installed && ['update','reload','applying'].includes(status);
  const busy=status==='applying';
  const blocked=requireUpdate && status!=='ready';
  const installing = useRef(false);

  useEffect(() => {
    if (!enabled) return;
    const display = window.matchMedia?.('(display-mode: standalone)');
    const sync = () => setInstalled(standalone());
    const network = () => setOnline(navigator.onLine !== false);
    const capture = event => {event.preventDefault(); setPrompt(event); setHidden(false);};
    const didInstall = () => {setInstalled(standalone()); setHidden(true); setPrompt(null); setInstructions(false);};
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

  async function install() {
    if (installing.current) return;
    if (!prompt) {setInstructions(value => !value); return;}
    installing.current = true;
    const event = prompt;
    setPrompt(null);
    try {
      await event.prompt();
      const result = await event.userChoice;
      if (result?.outcome === 'accepted') {setHidden(true); setInstructions(false);}
    } catch {
      setInstructions(true);
    } finally {installing.current = false;}
  }

  const showInstall = enabled && online && !installed && !hidden && !blocked;
  const showBar = enabled && !blocked && (showInstall || !online || updateReady || (installed && message));
  return <>
    {showBar && <section className={styles.bar} aria-label="Reservix aplikacija">
    {!online && <p className={styles.offline} role="status">Nema internetske veze. Za pregled i promjene rezervacija potrebna je veza s poslužiteljem. Ne ponavljajte spremanje dok ne provjerite stanje.</p>}
    {updateReady && <div className={styles.line}>
      <div className={styles.copy}><strong>Nova verzija Reservixa je spremna.</strong><span>Prije ažuriranja spremite izmjene u svim otvorenim prozorima. Aplikacija se može ponovno učitati.</span></div>
      <button type="button" className={styles.primary} disabled={!online || busy} onClick={apply}>{busy ? 'Ažuriranje…' : 'Ažuriraj aplikaciju'}</button>
    </div>}
    {showInstall && <div className={styles.line}>
      <div className={styles.copy}><strong>Reservix na početnom zaslonu</strong><span>Otvorite aplikaciju bez adresne trake preglednika.</span></div>
      <div className={styles.actions}><button type="button" className={styles.primary} onClick={install}>{prompt ? 'Instaliraj Reservix' : 'Kako instalirati?'}</button><button type="button" className={styles.dismiss} aria-label="Sakrij upute za instalaciju" onClick={() => {setHidden(true);setInstructions(false);}}>×</button></div>
    </div>}
    {showInstall && instructions && <div className={styles.instructions}>
      {appleMobile() ? <p>Otvorite Reservix u Safariju, dodirnite Dijeli, zatim Dodaj na početni zaslon (Add to Home Screen) i Dodaj. Ako se prikaže opcija Otvori kao web-aplikaciju, uključite je.</p> : <p>U Chromeu ili Edgeu otvorite izbornik preglednika i potražite Instaliraj aplikaciju ili Dodaj na početni zaslon. Dostupnost ovisi o pregledniku i sigurnoj HTTPS vezi. Na macOS-u Safari može nuditi Dodaj u Dock.</p>}
    </div>}
    {installed && message && <p role="alert" className={styles.offline}>{message}</p>}
  </section>}
    {typeof children==='function' && <div inert={blocked?'':undefined}>{children(blocked)}</div>}
    {blocked && <RequiredUpdateDialog status={status} online={online} message={message} onUpdate={apply} onCheck={check}/>}
  </>;
}
