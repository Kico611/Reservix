import { useModalErrorScroll } from "../../layouts/useModalErrorScroll";
import {useEffect,useId,useRef,useState} from 'react';
import AdminIcon from '../../layouts/AdminIcon';
import {weekdays,shiftDate,copyRows,validateRows} from './workingHoursDates';
import styles from './WorkingHoursPage.module.css';

export const MOBILE_QUERY='(max-width: 800px)';
export function useMobileHours(){
  const [mobile,setMobile]=useState(()=>typeof window.matchMedia==='function'&&window.matchMedia(MOBILE_QUERY).matches);
  useEffect(()=>{
    if(typeof window.matchMedia!=='function')return;
    const media=window.matchMedia(MOBILE_QUERY);
    const change=()=>setMobile(media.matches);
    change();media.addEventListener('change',change);
    return()=>media.removeEventListener('change',change);
  },[]);
  return mobile;
}
export function applyDayRows(rows,data,mode,index,value,targets=[]){
  const allowed=i=>Number.isInteger(i)&&i>=0&&i<7&&(mode==='standard'||shiftDate(data.week,i)>=data.today);
  if(!allowed(index)||!validateRows([value])||(mode==='standard'&&value===null))return rows;
  const copied=value===null?data.standard[index]:value;
  const selected=new Set(targets.filter(i=>i!==index&&allowed(i)));
  return rows.map((row,i)=>i===index?copyRows([value])[0]:selected.has(i)?copyRows([copied])[0]:row);
}
const shortDays=['Pon','Uto','Sri','Čet','Pet','Sub','Ned'];
const dateText=value=>new Intl.DateTimeFormat('hr-HR',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(`${value}T12:00:00Z`));
const rangeText=(start,end)=>`${dateText(start)} – ${dateText(end)}`;
function Sheet({title,subtitle,onClose,children}){
  const ref=useRef(null),titleId=useId();
  useEffect(()=>{
    const node=ref.current;
    node.showModal();
    return()=>{if(node.open)node.close();};
  },[]);
  useModalErrorScroll(ref);
  return <dialog ref={ref} className={styles.sheet} aria-labelledby={titleId} onCancel={e=>{e.preventDefault();onClose();}}>
    <div className={styles.sheetContent}>
      <div className={styles.sheetHandle} aria-hidden="true"/>
      <div className={styles.sheetHeader}><div><h3 id={titleId}>{title}</h3>{subtitle&&<p className={styles.muted}>{subtitle}</p>}</div><button type="button" aria-label="Zatvori" onClick={onClose}>×</button></div>
      {children}
    </div>
  </dialog>;
}

function DayEditor({index,rows,data,mode,onClose,onApply}){
  const [value,setValue]=useState(()=>copyRows([rows[index]])[0]);
  const [targets,setTargets]=useState([]),[copyOpen,setCopyOpen]=useState(false);
  const [error,setError]=useState('');
  const inherited=value===null;
  const intervals=inherited?data.standard[index]:value;
  const working=intervals.length>0;
  const date=shiftDate(data.week,index);
  const employee=data.employees.find(e=>e.id===data.employee_id);
  function edit(next){setValue(next);setError('');}
  function toggleWorking(){edit(working?[]:copyRows([data.standard[index]?.length?data.standard[index]:[['09:00','17:00']]])[0]);}
  function apply(){
    if(!validateRows([value])){setError('Provjerite početak i kraj smjena. Smjene se ne smiju preklapati.');return;}
    const eligible=targets.filter(i=>i!==index&&(mode==='standard'||shiftDate(data.week,i)>=data.today));
    onApply(index,value,eligible);onClose();
  }
  return <Sheet title={mode==='week'?`${weekdays[index]}, ${dateText(date)}`:weekdays[index]} subtitle={employee?.name||'Radno vrijeme'} onClose={onClose}>
    <label className={styles.switchLine}><strong>Radni dan</strong><input type="checkbox" checked={working} onChange={toggleWorking}/></label>
    {mode==='week'&&<p className={styles.muted}>{inherited?'Standardno radno vrijeme. Uređivanje stvara iznimku za ovaj datum.':'Posebno radno vrijeme za ovaj datum.'}</p>}
    {!working&&<p className={styles.muted}>Neradni dan</p>}
    {intervals.map(([start,end],j)=><div className={styles.mobileShift} key={j}>
      <span className={styles.muted}>Smjena {j+1}</span>
      <div className={styles.mobileShiftFields}>
        <label>Od<input type="time" step="60" aria-label={`Smjena ${j+1} od`} value={start} onChange={e=>edit(intervals.map((pair,k)=>k===j?[e.target.value,pair[1]]:pair))}/></label>
        <label>Do<input type="time" step="60" aria-label={`Smjena ${j+1} do`} value={end} onChange={e=>edit(intervals.map((pair,k)=>k===j?[pair[0],e.target.value]:pair))}/></label>
        <button type="button" aria-label={`Ukloni smjenu ${j+1}`} onClick={()=>edit(intervals.filter((_,k)=>k!==j))}>×</button>
      </div>
    </div>)}
    <button type="button" disabled={intervals.length>=8} onClick={()=>edit([...intervals,intervals.length?['','']:['09:00','17:00']])}>+ Dodaj smjenu</button>
    {mode==='week'&&!inherited&&<button type="button" onClick={()=>edit(null)}>Vrati standardno radno vrijeme</button>}
    <div className={styles.copyBox}>
      <button type="button" aria-expanded={copyOpen} onClick={()=>setCopyOpen(v=>!v)}>{copyOpen?'Sakrij kopiranje':'Kopiraj smjene na druge dane'}{targets.length?` (${targets.length})`:''}</button>
      {copyOpen&&<><p className={styles.muted}>Odabrani dani dobit će iste smjene{mode==='week'?' kao posebni raspored ovog tjedna':''}. Prethodne smjene tih dana bit će zamijenjene nakon spremanja.</p>
        <div className={styles.copyDays}>{weekdays.map((label,i)=>i!==index&&<label key={i}><input type="checkbox" disabled={mode==='week'&&shiftDate(data.week,i)<data.today} checked={targets.includes(i)} onChange={e=>setTargets(old=>e.target.checked?[...old,i]:old.filter(n=>n!==i))}/>{label}</label>)}</div></>}
    </div>
    {error&&<p className={styles.error} role="alert">{error}</p>}
    <p className={styles.muted}>Izmjene se spremaju tek kada na glavnom prikazu odaberete Spremi raspored.</p>
    <div className={styles.sheetActions}><button type="button" onClick={onClose}>Odustani</button><button type="button" className={styles.primary} data-reveal-modal-error="true" onClick={apply}>Primijeni izmjene</button></div>
  </Sheet>;
}

function PublicationEditor({data,editable,dirty,busy,onClose,onPublication,onRefresh}){
  const [manual,setManual]=useState(data.manual_publication);
  return <Sheet title={editable?'Objavljivanje rasporeda':'Opcije rasporeda'} onClose={onClose}>
    {editable&&<>
      <label className={styles.radioCard}><input type="radio" name="publication-mode" checked={!manual} onChange={()=>setManual(false)} disabled={dirty||busy}/><span><strong>Automatska objava</strong><span className={styles.muted}>Klijenti mogu rezervirati prema radnom vremenu bez dodatne objave.</span></span></label>
      <label className={styles.radioCard}><input type="radio" name="publication-mode" checked={manual} onChange={()=>setManual(true)} disabled={dirty||busy}/><span><strong>Ručna objava</strong><span className={styles.muted}>Objavljujete svaki tjedan za sve zaposlenike.</span></span></label>
      {dirty&&<p className={styles.muted}>Najprije spremite ili odbacite izmjene rasporeda.</p>}
      <button type="button" className={styles.primary} disabled={busy||dirty||manual===data.manual_publication} onClick={()=>{onClose();onPublication({action:'mode',manual,expected_manual:data.manual_publication});}}>Spremi postavke</button>
    </>}
    <button type="button" disabled={busy} onClick={async()=>{if(await onRefresh())onClose();}}>Ponovno učitaj raspored</button>
  </Sheet>;
}

export default function WorkingHoursMobile({data,canManagePublication = data.can_manage === true,rows,mode,day,busy,editable,dirty,onMode,onNavigate,onEmployee,onApply,onSave,onDiscard,onReset,onPublication,onRefresh}){
  const [editor,setEditor]=useState(null);
  const end=shiftDate(data.week,6);
  const canPublish = canManagePublication &&data.manual_publication&&!data.published&&end>=data.today;
  return <div className={styles.mobilePage}>
    <section className={styles.mobilePanel}>
      <div className={styles.mobileHeading}><div><h2>Radno vrijeme</h2><p className={styles.muted}>{data.timezone}</p></div><button type="button" aria-label="Postavke rasporeda" disabled={busy} onClick={()=>setEditor('publication')}><AdminIcon name="settings"/></button></div>
      {editable&&data.employees.length>1&&<label>Zaposlenik<select value={data.employee_id||''} disabled={busy} onChange={e=>onEmployee(e.target.value)}>{data.employees.map(e=><option key={e.id} value={e.id}>{e.name}</option>)}</select></label>}
      {!data.employee_id?<p className={styles.muted}>Prvo dodajte aktivnog zaposlenika.</p>:<>
        <div className={styles.mobileTabs}><button type="button" aria-pressed={mode==='week'} disabled={busy} onClick={()=>onMode('week')}>Tjedni raspored</button><button type="button" aria-pressed={mode==='standard'} disabled={busy} onClick={()=>onMode('standard')}>Standardni</button></div>
        {mode==='week'?<>
          <div className={styles.weekNav}><button type="button" disabled={busy} aria-label="Prethodni tjedan" onClick={()=>onNavigate(shiftDate(data.week,-7))}>‹</button><strong>{rangeText(data.week,end)}</strong><button type="button" disabled={busy} aria-label="Sljedeći tjedan" onClick={()=>onNavigate(shiftDate(data.week,7))}>›</button></div>
          <div className={styles.dateNav}><button type="button" disabled={busy} onClick={()=>onNavigate(data.today)}>Danas</button><label>Odaberi datum<input type="date" value={day||data.week} disabled={busy} onChange={e=>{if(e.target.value)onNavigate(e.target.value);}}/></label></div>
          <div className={styles.mobileStatus}><div><strong className={data.published?styles.published:styles.unpublished}>{data.published?'Raspored objavljen':'Raspored nije objavljen'}</strong><p className={styles.muted}>{data.manual_publication?'Ručna objava · cijeli salon':'Automatska objava'}</p></div>{canPublish&&<button type="button" className={styles.primary} disabled={busy||dirty} onClick={()=>onPublication({action:'publish',week:data.week})}>Objavi tjedan za sve</button>}{canPublish&&dirty&&<p className={styles.muted}>Najprije spremite izmjene.</p>}</div>
        </>:<p className={styles.muted}>Ponavlja se svaki tjedan, osim dana s posebnim rasporedom.</p>}
      </>}
    </section>
    {rows&&data.employee_id&&<div className={styles.mobileDays}>{rows.map((row,i)=>{
      const date=shiftDate(data.week,i),past=mode==='week'&&date<data.today;
      const intervals=row===null?data.standard[i]:row;
      const content=<><span className={styles.dayDate}><span>{shortDays[i]}</span>{mode==='week'&&<strong>{Number(date.slice(-2))}</strong>}</span><span className={styles.dayTimes}>{intervals.length?intervals.map(([a,b],j)=><strong key={j}>{a} – {b}</strong>):<span className={styles.muted}>Neradni dan</span>}{mode==='week'&&row!==null&&<span className={styles.special}>Izmijenjeno</span>}{past&&<span className={styles.muted}>Prošli dan</span>}</span>{editable&&!past&&<span className={styles.editMark} aria-hidden="true">›</span>}</>;
      return editable&&!past?<button type="button" className={styles.mobileDay} disabled={busy} key={i} aria-label={`Uredi ${weekdays[i]}`} onClick={()=>setEditor(i)}>{content}</button>:<div key={i} className={styles.mobileDay}>{content}</div>;
    })}</div>}
    {editable&&rows&&mode==='week'&&<button type="button" disabled={busy||end<data.today} onClick={onReset}>Vrati tjedan na standardno</button>}
    {editable&&rows&&dirty&&<div className={styles.mobileSave}><p>Imate nespremljene izmjene.</p><div className={styles.sheetActions}><button type="button" disabled={busy} onClick={onDiscard}>Odustani</button><button type="button" className={styles.primary} disabled={busy} onClick={onSave}>{busy?'Spremanje…':'Spremi raspored'}</button></div></div>}
    {typeof editor==='number'&&editable&&rows&&<DayEditor index={editor} rows={rows} data={data} mode={mode} onClose={()=>setEditor(null)} onApply={onApply}/>}
    {editor==='publication'&&<PublicationEditor data={data} editable={canManagePublication} dirty={dirty} busy={busy} onClose={()=>setEditor(null)} onPublication={onPublication} onRefresh={onRefresh}/>}
  </div>;
}
