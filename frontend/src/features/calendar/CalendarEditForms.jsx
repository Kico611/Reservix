import {useConfirm} from '../../layouts/useConfirm';
import {useEffect,useRef,useState} from 'react';
import {calendarRequest} from './calendarApi';
import {timeLabel,shiftDate} from './calendarDates';
import styles from './CalendarPage.module.css';

export const localDay=(iso,zone)=>{
  const parts=new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(iso));
  const values=Object.fromEntries(parts.map(p=>[p.type,p.value]));
  return `${values.year}-${values.month}-${values.day}`;
};

export function AppointmentEdit({appointment,mode,workspace,zone,onError,onClose,onSaved}){
  const ask=useConfirm();
  const [catalog,setCatalog]=useState(null),[service,setService]=useState(appointment.service_id),[employee,setEmployee]=useState(appointment.employee_id),[day,setDay]=useState(localDay(appointment.starts_at,zone));
  const [slots,setSlots]=useState(null),[selected,setSelected]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false),[retry,setRetry]=useState(0);
  const lock=useRef(false);
  useEffect(()=>{if(mode!=='move')return;const c=new AbortController();calendarRequest(workspace,'calendar/catalog',{},{signal:c.signal}).then(d=>{if(!c.signal.aborted)setCatalog(d);}).catch(e=>{if(!c.signal.aborted){setError(e.message);onError(e);}});return()=>c.abort();},[mode,workspace,retry,onError]);
  const options=catalog?.find(s=>s.id===service)?.employees || [];
  const validEmployee=options.some(e=>e.id===employee);
  useEffect(()=>{setSlots(null);setSelected('');if(mode!=='move'||!validEmployee||!day)return;const c=new AbortController();calendarRequest(workspace,`appointments/${appointment.id}/slots`,{employee_id:employee,service_id:service,day},{signal:c.signal}).then(d=>{if(!c.signal.aborted)setSlots(d);}).catch(e=>{if(!c.signal.aborted){setError(e.message);onError(e);}});return()=>c.abort();},[mode,workspace,appointment.id,employee,service,day,validEmployee,retry,onError]);
  const slot=slots?.find(s=>s.starts_at===selected);
  async function submit(e){e.preventDefault();if(lock.current||(mode==='move'&&!slot))return;
    const form=new FormData(e.currentTarget);
    if(mode==='move'&&!(await ask('Klijenta obavijestite ručno.',{title:'Premjestiti rezervaciju?',confirmLabel:'Premjesti'})))return;
    if(lock.current)return;
    lock.current=true;setBusy(true);setError('');
    try{const body=mode==='move'?{version:appointment.version,employee_id:employee,service_id:service,starts_at:slot.starts_at,ends_at:slot.ends_at,price:slot.price??'',currency:slot.currency}:{version:appointment.version,notes:String(form.get('notes'))};
      const result=await calendarRequest(workspace,`appointments/${appointment.id}/${mode==='move'?'move':'notes'}`,{},{body});
      onSaved(mode==='move'?`Rezervacija je premještena. Obavijestite klijenta ručno.${result.reminder_recorded?' Podsjetnik je već evidentiran; neće se automatski ponoviti.':''}`:'Napomena je spremljena.',mode==='move'?day:undefined);
    }catch(err){setError(err.message);onError(err);setRetry(v=>v+1);}finally{lock.current=false;setBusy(false);}
  }
  return <section className={styles.panel} aria-label={mode==='move'?'Premjesti rezervaciju':'Uredi napomenu'}>
    <div className={styles.sectionHeader}><h2 className={styles.heading}>{mode==='move'?'Premjesti rezervaciju':'Uredi napomenu'}</h2><button className={styles.button} type="button" disabled={busy} onClick={onClose}>Zatvori</button></div>
    <p className={styles.muted}>{appointment.customer_name || 'Klijent bez imena'} · {appointment.service_name}</p>
    {error&&<p className={styles.error} role="alert">{error} Ako je rezervacija promijenjena, zatvorite obrazac i osvježite raspored.</p>}
    {mode==='move'&&!catalog?<><p className={styles.muted}>Učitavanje usluga…</p>{error&&<button type="button" className={styles.button} onClick={()=>setRetry(v=>v+1)}>Pokušaj ponovno</button>}</>:<form className={styles.form} onSubmit={submit}><fieldset className={styles.fields} disabled={busy}>
      {mode==='move'?<>
        <label className={styles.field}>Usluga<select required value={service} onChange={e=>{setService(e.target.value);setEmployee(workspace.role === "employee" ? workspace.employee_id : "");setError('');setSlots(null);setSelected('');}}><option value="">Odaberi uslugu</option>{catalog.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <label className={styles.field}>Zaposlenik<select required value={validEmployee ? employee : ""} disabled={workspace.role === "employee"} onChange={e=>{setEmployee(e.target.value);setError('');setSlots(null);setSelected('');}}><option value="">Odaberi zaposlenika</option>{options.map(e=><option key={e.id} value={e.id}>{e.name}</option>)}</select></label>
        <label className={styles.field}>Datum<input required type="date" value={day} onChange={e=>{setDay(e.target.value);setError('');setSlots(null);setSelected('');}}/></label>
        <label className={styles.field}>Novi termin<select required disabled={!slots?.length} value={selected} onChange={e=>setSelected(e.target.value)}><option value="">{!validEmployee?'Odaberi zaposlenika':slots===null?'Učitavanje…':slots.length?'Odaberi vrijeme':'Nema slobodnih termina'}</option>{slots?.map(s=><option key={s.starts_at} value={s.starts_at}>{timeLabel(s.starts_at,zone)} – {timeLabel(s.ends_at,zone)}{s.price!==null?` · ${s.price} ${s.currency}`:''}</option>)}</select></label>
        <p className={styles.muted}>Cijena i trajanje prema novoj usluzi i zaposleniku. Automatska WhatsApp potvrda promjene nije uključena.</p>
      </>:<label className={styles.field}>Napomena<textarea name="notes" maxLength={500} rows={4} defaultValue={appointment.notes||''}/></label>}
      <button className={styles.primary} disabled={busy||(mode==='move'&&!slot)} type="submit">{busy?'Spremanje…':mode==='move'?'Potvrdi promjenu':'Spremi napomenu'}</button>
    </fieldset></form>}
  </section>;
}

export function BlockForm({workspace,employees,initialDay,initialEmployee,onError,onClose,onSaved}){
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[day,setDay]=useState(initialDay),[endDay,setEndDay]=useState(initialDay);
  const [blockType,setBlockType]=useState('break');
  const allDay=blockType==='vacation'||blockType==='sick_leave';
  const lock=useRef(false);
  async function submit(e){e.preventDefault();if(lock.current)return;
    const body=Object.fromEntries(new FormData(e.currentTarget));
    if(allDay){
      if(!day||!endDay||endDay<day||endDay>shiftDate(day,30)){
        setError('Odaberite najviše 31 uzastopni dan.');return;
      }
      body.start_time='00:00';body.end_date=shiftDate(endDay,1);body.end_time='00:00';
    }
    lock.current=true;setBusy(true);setError('');
    try{await calendarRequest(workspace,'calendar/blocks',{},{body});onSaved('Termin je blokiran.');}catch(err){setError(err.message);onError(err);}finally{lock.current=false;setBusy(false);}}
  return <section className={styles.panel} aria-label="Blokiraj vrijeme"><div className={styles.sectionHeader}><h2 className={styles.heading}>Blokiraj vrijeme</h2><button className={styles.button} type="button" disabled={busy} onClick={onClose}>Zatvori</button></div>
    {error&&<p className={styles.error} role="alert">{error} Provjerite postojeće rezervacije i blokade.</p>}
    <form className={styles.form} onSubmit={submit}><fieldset className={styles.fields} disabled={busy}>
      {workspace.role === "employee" ? <label className={styles.field}>Zaposlenik
        <input type="text" readOnly value={workspace.employee_name || "Moj raspored"}/>
        <input type="hidden" name="employee_id" value={workspace.employee_id}/>
      </label> : <label className={styles.field}>Zaposlenik<select name="employee_id" required defaultValue={initialEmployee||''}><option value="">Odaberi zaposlenika</option>{employees.filter(e=>e.active).map(e=><option key={e.id} value={e.id}>{e.name}</option>)}</select></label>}
      <label className={styles.field}>Vrsta blokade<select name="block_type" value={blockType} onChange={e=>{setBlockType(e.target.value);setError('');}}><option value="break">Pauza</option><option value="vacation">Godišnji odmor</option><option value="sick_leave">Bolovanje</option><option value="personal">Privatno</option><option value="other">Ostalo</option></select></label>
      <label className={styles.field}>Početni datum<input type="date" name="start_date" required value={day} onChange={e=>{setDay(e.target.value);if(endDay<e.target.value)setEndDay(e.target.value);}}/></label>
      {!allDay&&<label className={styles.field}>Početak<input type="time" name="start_time" required defaultValue="12:00"/></label>}
      <label className={styles.field}>{allDay?'Posljednji dan (uključen)':'Završni datum'}<input type="date" name="end_date" min={day} max={allDay&&day?shiftDate(day,30):undefined} required value={endDay} onChange={e=>setEndDay(e.target.value)}/></label>
      {!allDay&&<label className={styles.field}>Kraj<input type="time" name="end_time" required defaultValue="13:00"/></label>}
      {allDay&&<p className={styles.muted}>Blokirani su svi odabrani dani, uključujući posljednji. Ako odsutnost počinje danas, blokada vrijedi od trenutka spremanja.</p>}
      <label className={styles.field}>Razlog (neobavezno)<textarea name="reason" maxLength={500} rows={2}/></label>
      <p className={styles.muted}>Vrijeme se računa u vremenskoj zoni salona. Postojeće potvrđene rezervacije ne otkazuju se automatski.</p>
      <button className={styles.primary} type="submit" disabled={busy}>{busy?'Spremanje…':'Blokiraj termin'}</button>
    </fieldset></form>
  </section>;
}
