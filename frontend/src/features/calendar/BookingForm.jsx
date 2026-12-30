import {useEffect,useRef,useState} from 'react';
import {calendarRequest} from './calendarApi';
import {timeLabel} from './calendarDates';
import styles from './CalendarPage.module.css';

export default function BookingForm({workspace, initialDay, zone, onClose, onSaved, onError}) {
  const [catalog,setCatalog]=useState(null),[serviceId,setService]=useState(''),[employeeId,setEmployee]=useState(workspace.role === "employee" ? workspace.employee_id : ""),[day,setDay]=useState(initialDay);
  const [slots,setSlots]=useState(null),[selected,setSelected]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[retry,setRetry]=useState(0);
  const lock=useRef(false);
  useEffect(()=>{const controller=new AbortController();setCatalog(null);calendarRequest(workspace,'calendar/catalog',{}, {signal:controller.signal}).then(data=>{if(!controller.signal.aborted)setCatalog(data);}).catch(e=>{if(!controller.signal.aborted){setError(e.message);onError(e);}});return ()=>controller.abort();},[workspace,retry,onError]);
  useEffect(()=>{setSlots(null);setSelected('');if(!serviceId||!employeeId||!day)return;const controller=new AbortController();calendarRequest(workspace,'calendar/slots',{service_id:serviceId,employee_id:employeeId,day},{signal:controller.signal}).then(data=>{if(!controller.signal.aborted)setSlots(data);}).catch(e=>{if(!controller.signal.aborted){setError(e.message);onError(e);}});return ()=>controller.abort();},[workspace,serviceId,employeeId,day,retry,onError]);
  const service=catalog?.find(s=>s.id===serviceId);
  const slot=slots?.find(s=>s.starts_at===selected);
  async function submit(event){event.preventDefault();if(lock.current||!slot)return;const form=new FormData(event.currentTarget);lock.current=true;setBusy(true);setError('');try{await calendarRequest(workspace,'appointments',{}, {body:{employee_id:employeeId,service_id:serviceId,starts_at:slot.starts_at,ends_at:slot.ends_at,price:slot.price??'',currency:slot.currency,customer_name:String(form.get('name')),phone_number:String(form.get('phone')),notes:String(form.get('notes'))}});onSaved();}catch(e){setError(e.message);onError(e);setRetry(v=>v+1);}finally{lock.current=false;setBusy(false);}}
  return <section className={styles.panel} aria-label="Nova rezervacija"><div className={styles.sectionHeader}><h2 className={styles.heading}>Nova rezervacija</h2><button type="button" className={styles.button} disabled={busy} onClick={onClose}>Zatvori</button></div>
    {error&&<p role="alert" className={styles.error}>{error}</p>}
    {!catalog?<><p className={styles.muted}>Učitavanje usluga…</p>{error&&<button type="button" className={styles.button} onClick={()=>{setError('');setRetry(v=>v+1);}}>Pokušaj ponovno</button>}</>:<form onSubmit={submit} className={styles.form}><fieldset className={styles.fields} disabled={busy}>
      <label className={styles.field}>Usluga<select required value={serviceId} onChange={e=>{setService(e.target.value);setEmployee(workspace.role === "employee" ? workspace.employee_id : "");setError('');}}><option value="">Odaberi uslugu</option>{catalog.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      <label className={styles.field}>Zaposlenik<select required value={employeeId} disabled={!service || workspace.role === "employee"} onChange={e=>{setEmployee(e.target.value);setError('');}}><option value="">Odaberi zaposlenika</option>{service?.employees.map(e=><option key={e.id} value={e.id}>{e.name}</option>)}</select></label>
      <label className={styles.field}>Datum<input type="date" required value={day} onChange={e=>{setDay(e.target.value);setError('');}}/></label>
      <label className={styles.field}>Slobodan termin<select required value={selected} disabled={!slots?.length} onChange={e=>setSelected(e.target.value)}><option value="">{!employeeId?'Prvo odaberi zaposlenika':slots===null?'Učitavanje…':slots.length?'Odaberi vrijeme':'Nema slobodnih termina'}</option>{slots?.map(s=><option key={s.starts_at} value={s.starts_at}>{timeLabel(s.starts_at,zone)} – {timeLabel(s.ends_at,zone)}{s.price!==null?` · ${s.price} ${s.currency}`:''}</option>)}</select></label>
      <label className={styles.field}>Ime klijenta<input name="name" maxLength={150} required placeholder="Ime i prezime"/></label>
      <label className={styles.field}>Telefon (neobavezno)<input name="phone" type="tel" maxLength={16} placeholder="+387..."/></label>
      <label className={styles.field}>Napomena (neobavezno)<textarea name="notes" maxLength={500} rows={2}/></label>
      <p className={styles.muted}>Ako telefon pripada postojećem klijentu, rezervacija se povezuje s njim. WhatsApp potvrda se ne šalje automatski.</p>
      <button className={styles.primary} type="submit" disabled={busy||!slot}>{busy?'Spremanje…':'Potvrdi rezervaciju'}</button>
    </fieldset></form>}
  </section>;
}
