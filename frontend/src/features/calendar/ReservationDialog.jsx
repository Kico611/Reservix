import {useEffect,useRef} from 'react';
import styles from './ReservationDialog.module.css';

export default function ReservationDialog({children,onDismiss,allowDismiss}){
  const ref=useRef(null);
  useEffect(()=>{
    const dialog=ref.current,previous=document.activeElement;
    if(typeof dialog.showModal==='function'){dialog.showModal();}else{dialog.setAttribute('open','');}
    return()=>{if(typeof dialog.close==='function'&&dialog.open)dialog.close();else dialog.removeAttribute('open');if(previous?.isConnected&&typeof previous.focus==='function')previous.focus();};
  },[]);
  return <dialog ref={ref} className={styles.dialog} aria-label="Detalji i uređivanje rezervacije" onCancel={e=>{e.preventDefault();if(allowDismiss)onDismiss();}}>{children}</dialog>;
}
