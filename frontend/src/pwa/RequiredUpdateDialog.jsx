import {useEffect,useRef} from 'react';
import styles from './PwaControls.module.css';
export default function RequiredUpdateDialog({status,online,message,onUpdate,onCheck}){
  const ref=useRef(null);
  useEffect(()=>{const d=ref.current;if(typeof d.showModal==='function')d.showModal();else d.setAttribute('open','');return()=>{if(d.open&&typeof d.close==='function')d.close();};},[]);
  const update=status==='update'||status==='reload'||status==='applying';
  const busy=status==='checking'||status==='applying';
  return <dialog ref={ref} data-pwa-update="true" className={styles.requiredDialog} aria-labelledby="required-update-title" aria-describedby="required-update-copy" onCancel={e=>e.preventDefault()}>
    <div className={styles.updateIcon} aria-hidden="true"><svg viewBox="0 0 24 24" width="27" height="27" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M20 7v5h-5M4 17v-5h5m-4-2a8 8 0 0 1 15-2m-1 6a8 8 0 0 1-15 2"/></svg></div>
    <h2 id="required-update-title">{update?'Potrebno ažuriranje':status==='error'?'Provjera verzije nije uspjela':'Provjera verzije…'}</h2>
    <p id="required-update-copy">{update?'Nova verzija Reservixa je dostupna. Za nastavak korištenja potrebno je ažurirati aplikaciju.':status==='error'?'Prije ulaska u aplikaciju potrebno je provjeriti dostupnost nove verzije.':'Provjeravamo je li dostupna nova verzija Reservixa.'}</p>
    {message&&<p role="alert" className={styles.offline}>{message}</p>}
    {!online&&<p role="status" className={styles.offline}>Nema internetske veze.</p>}
    <button type="button" className={styles.updateButton} disabled={busy||!online} onClick={update?onUpdate:onCheck}>{status==='applying'?'Ažuriranje…':status==='checking'?'Provjera…':update?'Ažuriraj aplikaciju':'Pokušaj ponovno'}</button>
  </dialog>;
}
