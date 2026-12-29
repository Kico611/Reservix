import {useEffect,useRef,useState} from 'react';
import {useWorkspace} from '../workspace/WorkspaceContext';
import {hoursRequest} from './workingHoursApi';
import {weekdays,shiftDate,copyRows,validateRows} from './workingHoursDates';
import styles from './WorkingHoursPage.module.css';
const localDate=value=>new Intl.DateTimeFormat('hr-HR',{dateStyle:'medium',timeZone:'UTC'}).format(new Date(`${value}T12:00:00Z`));
const localTime=(value,zone)=>new Intl.DateTimeFormat('hr-HR',{dateStyle:'short',timeStyle:'short',timeZone:zone}).format(new Date(value));

function Day({index,row,base,mode,day,disabled,editable,onChange}){
  const inherited=row===null, intervals=inherited?base:row;
  return <article className={styles.day}><div className={styles.dayHeading}><div><h3>{weekdays[index]}</h3>{day&&<span className={styles.muted}>{localDate(day)}</span>}</div>{mode==='week'&&<span className={inherited?styles.muted:styles.special}>{inherited?'Standardno':'Izmijenjeno'}</span>}</div>
    {editable&&mode==='week'&&<div className={styles.actions}>{inherited?<button type="button" disabled={disabled} onClick={()=>onChange(copyRows([base])[0])}>Uredi dan</button>:<button type="button" disabled={disabled} onClick={()=>onChange(null)}>Vrati standardno</button>}</div>}
    {intervals.length===0&&<p className={styles.muted}>Neradni dan</p>}
    {intervals.map(([start,end],j)=><div className={styles.interval} key={j}>{editable&&!inherited&&!disabled?<><label>Od<input type="time" step="any" aria-label={`${weekdays[index]} od ${j+1}`} value={start} onChange={e=>onChange(row.map((pair,k)=>k===j?[e.target.value,pair[1]]:pair))}/></label><label>Do<input type="time" step="any" aria-label={`${weekdays[index]} do ${j+1}`} value={end} onChange={e=>onChange(row.map((pair,k)=>k===j?[pair[0],e.target.value]:pair))}/></label><button type="button" aria-label={`Ukloni smjenu ${weekdays[index]} ${j+1}`} onClick={()=>onChange(row.filter((_,k)=>k!==j))}>Ukloni</button></>:<span>{start} – {end}</span>}</div>)}
    {editable&&!inherited&&!disabled&&<div className={styles.actions}><button type="button" disabled={row.length>=8} onClick={()=>onChange([...row,['09:00','17:00']])}>+ Dodaj smjenu</button>{row.length>0&&<button type="button" onClick={()=>onChange([])}>Neradni dan</button>}</div>}
  </article>;
}

export default function WorkingHoursPage(){
  const {workspace,role,onLogout}=useWorkspace();
  const [employee,setEmployee]=useState(workspace.role==='employee'?workspace.employee_id:'');
  const [day,setDay]=useState('');const [mode,setMode]=useState('week');const [data,setData]=useState(null);const [draft,setDraft]=useState(null);
  const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const [error,setError]=useState('');const [conflicts,setConflicts]=useState([]);const [notice,setNotice]=useState('');const [revision,setRevision]=useState(0);const lock=useRef(false);const mounted=useRef(false);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  function handle(e){if(e.status===401){onLogout();return;}setError(e.message||'Zahtjev nije uspio.');setConflicts(e.conflicts||[]);}
  useEffect(()=>{const c=new AbortController();setLoading(true);setData(null);setDraft(null);setError('');setConflicts([]);
    hoursRequest(workspace,{employeeId:employee,day,signal:c.signal}).then(value=>{if(!c.signal.aborted){setData(value);setLoading(false);}}).catch(e=>{if(!c.signal.aborted){handle(e);setLoading(false);}});return()=>c.abort();
  },[workspace,employee,day,revision,onLogout]);
  const editable=role==='owner'&&data?.can_manage;
  const original=data?.[mode==='standard'?'standard':'exceptions'];const rows=draft??original;
  const dirty=Boolean(draft&&JSON.stringify(draft)!==JSON.stringify(original));
  function update(index,value){setDraft(prev=>(prev??copyRows(original)).map((row,i)=>i===index?value:row));setNotice('');}
  function discard(){if(dirty&&!window.confirm('Odbaciti nespremljene izmjene?'))return false;setDraft(null);setError('');setConflicts([]);setNotice('');return true;}
  function navigate(value){if(discard()){setDay(value);}}
  function switchMode(value){if(mode!==value&&discard())setMode(value);}
  async function save(){if(lock.current||!dirty||!editable)return;if(!validateRows(rows)){setError('Smjene moraju imati ispravno vrijeme i ne smiju se preklapati.');return;}lock.current=true;setBusy(true);setError('');setConflicts([]);setNotice('');try{await hoursRequest(workspace,{employeeId:data.employee_id,body:{mode,week:data.week,version:data.version,schedule:rows}});if(mounted.current){setDraft(null);setNotice('Raspored spremljen.');setRevision(n=>n+1);}}catch(e){if(mounted.current)handle(e);}finally{lock.current=false;if(mounted.current)setBusy(false);}}
  async function publication(body){
    if(lock.current||dirty||!editable||!data)return;
    if(body.action==='mode'){
      if(!window.confirm(body.manual?'Uključiti ručnu objavu? Novi termini neće biti dostupni dok ne objavite tjedan. Postojeće rezervacije ostaju.':'Uključiti automatsku objavu? Svi budući tjedni bit će dostupni prema radnom vremenu.'))return;
    }else if(!window.confirm('Objaviti prikazani tjedan za sve zaposlenike? Klijenti će moći rezervirati termine.'))return;
    lock.current=true;setBusy(true);setError('');setConflicts([]);setNotice('');
    try{await hoursRequest(workspace,{publication:true,body});if(mounted.current){setNotice(body.action==='publish'?'Raspored objavljen za sve zaposlenike.':'Način objave spremljen.');setRevision(n=>n+1);}}
    catch(e){if(mounted.current)handle(e);}finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  const resetWeek=()=>{if(window.confirm('Vratiti buduće dane ovog tjedna na standardno radno vrijeme?'))setDraft(rows.map((row,i)=>shiftDate(data.week,i)<data.today?row:null));};
  return <div className={styles.page}>
    {error&&<div className={styles.error} role="alert">{error}{conflicts.length>0&&data&&<><p>Postoje potvrđene rezervacije izvan novog rasporeda. Prvo ih premjestite ili otkažite.</p><ul>{conflicts.map(c=><li key={c.id}>{localTime(c.starts_at,data.timezone)} – {localTime(c.ends_at,data.timezone)}</li>)}</ul></>}</div>}
    {notice&&<p className={styles.notice} role="status">{notice}</p>}
    {loading&&<p role="status" className={styles.muted}>Učitavanje rasporeda…</p>}
    {!data&&!loading&&<button type="button" onClick={()=>setRevision(n=>n+1)}>Pokušaj ponovno</button>}
    {data&&<><section className={styles.panel}><div className={styles.header}><div><h2>Radno vrijeme</h2><p className={styles.muted}>{data.timezone}</p></div><button type="button" disabled={busy} onClick={()=>{if(discard())setRevision(n=>n+1);}}>Osvježi</button></div>
      {editable&&<div className={styles.publication}><label>Objavljivanje rasporeda<select value={data.manual_publication?'manual':'auto'} disabled={busy||dirty} onChange={e=>publication({action:'mode',manual:e.target.value==='manual',expected_manual:data.manual_publication})}><option value="auto">Automatski svaki tjedan</option><option value="manual">Želim sam objaviti svaki tjedan</option></select></label><p className={styles.muted}>{data.manual_publication?'Klijenti mogu rezervirati tek nakon objave tjedna.':'Klijenti mogu rezervirati prema radnom vremenu bez dodatne objave.'}</p></div>}
      {editable&&data.employees.length>0&&<label>Zaposlenik<select value={data.employee_id||''} disabled={busy} onChange={e=>{if(discard())setEmployee(e.target.value);}}>{data.employees.map(e=><option key={e.id} value={e.id}>{e.name}</option>)}</select></label>}
      {!data.employee_id?<p className={styles.muted}>Prvo dodajte aktivnog zaposlenika.</p>:<><div className={styles.tabs}><button type="button" aria-pressed={mode==='week'} disabled={busy} onClick={()=>switchMode('week')}>Tjedni raspored</button><button type="button" aria-pressed={mode==='standard'} disabled={busy} onClick={()=>switchMode('standard')}>Standardno radno vrijeme</button></div>
      {mode==='week'?<><div className={styles.actions}><button type="button" disabled={busy} aria-label="Prethodni tjedan" onClick={()=>navigate(shiftDate(data.week,-7))}>‹</button><button type="button" disabled={busy} onClick={()=>navigate(data.today)}>Danas</button><button type="button" disabled={busy} aria-label="Sljedeći tjedan" onClick={()=>navigate(shiftDate(data.week,7))}>›</button><strong>{localDate(data.week)} – {localDate(shiftDate(data.week,6))}</strong><label>Odaberi datum<input type="date" value={day||data.week} disabled={busy} onChange={e=>{if(e.target.value)navigate(e.target.value);}}/></label></div><div className={styles.publication}><strong className={data.published?styles.published:styles.unpublished}>{data.published?'Raspored je objavljen':'Raspored nije objavljen'}</strong>{editable&&data.manual_publication&&!data.published&&shiftDate(data.week,6)>=data.today&&<><p className={styles.muted}>Objava vrijedi za sve zaposlenike, ne samo za odabranog.</p><button type="button" className={styles.primary} disabled={busy||dirty} onClick={()=>publication({action:'publish',week:data.week})}>Objavi tjedan za sve zaposlenike</button>{dirty&&<p className={styles.muted}>Najprije spremite promjene.</p>}</>}</div><p className={styles.muted}>Prikazano je radno vrijeme za ovaj tjedan. Uredite samo dane koji se razlikuju od standardnog rasporeda.</p>{editable&&<div className={styles.actions}><button type="button" disabled={busy||shiftDate(data.week,6)<data.today} onClick={resetWeek}>Vrati tjedan na standardno</button></div>}</>:<p className={styles.muted}>Ponavlja se svaki tjedan osim dana s posebnim radnim vremenom. Promjena vrijedi za sve dane bez iznimke.</p>}
      </>}</section>
      {rows&&<div className={styles.days}>{rows.map((row,i)=><Day key={`${mode}-${i}`} index={i} row={row} base={data.standard[i]} mode={mode} day={mode==='week'?shiftDate(data.week,i):null} disabled={busy||(mode==='week'&&shiftDate(data.week,i)<data.today)} editable={editable} onChange={value=>update(i,value)}/>)}</div>}
      {editable&&rows&&<section className={styles.panel}><div className={styles.actions}><button type="button" className={styles.primary} disabled={busy||!dirty} onClick={save}>{busy?'Spremanje…':'Spremi raspored'}</button><button type="button" disabled={busy||!dirty} onClick={discard}>Odustani od izmjena</button></div>{dirty&&<p className={styles.muted}>Imate nespremljene izmjene.</p>}</section>}
    </>}
  </div>;
}
