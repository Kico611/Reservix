import { useModalErrorScroll } from "./useModalErrorScroll";
import {useEffect,useRef} from 'react';
import styles from './FormSheet.module.css';

// A native dialog gives keyboard focus containment and an inert background.
// Keep the original page/form state; only the presentation changes.
export default function FormSheet({children,label,busy=false,onClose}) {
  const ref=useRef(null);
  useEffect(()=>{
    const dialog=ref.current, previous=document.activeElement;
    if(typeof dialog.showModal==='function') dialog.showModal();
    else dialog.setAttribute('open','');
    return ()=>{
      if(typeof dialog.close==='function'&&dialog.open)dialog.close();
      else dialog.removeAttribute('open');
      if(previous?.isConnected&&typeof previous.focus==='function')previous.focus({preventScroll:true});
    };
  },[]);
  useModalErrorScroll(ref);
  return <dialog ref={ref} className={styles.dialog} aria-label={label}
    onCancel={event=>{event.preventDefault();if(!busy)onClose?.();}}>
    <div className={styles.handle} aria-hidden="true"/>
    {children}
  </dialog>;
}
