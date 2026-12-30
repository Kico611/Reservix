import { useConfirm } from '../../layouts/useConfirm';
import {useEffect,useRef,useState} from 'react';
import {useWorkspace} from '../workspace/WorkspaceContext';
import {serviceRequest} from './serviceApi';
import {serviceForm,servicePayload} from './serviceFields';
import FormSheet from '../../layouts/FormSheet';
import styles from './ServicesPage.module.css';
const money=(value,currency)=>value==null?'Cijena nije određena':`${new Intl.NumberFormat('hr-HR',{minimumFractionDigits:2,maximumFractionDigits:2}).format(Number(value))} ${currency}`;
export default function ServicesPage(){
  const ask = useConfirm();
  const {workspace,onLogout,refresh}=useWorkspace();
  const [data,setData]=useState(null),[version,setVersion]=useState(0),[error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false),[form,setForm]=useState(null),[search,setSearch]=useState(''),[filter,setFilter]=useState('all');
  const lock=useRef(false), mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;}},[]);
  useEffect(()=>{const c=new AbortController();serviceRequest(workspace,'',{signal:c.signal}).then(r=>{if(!c.signal.aborted)setData(r);}).catch(e=>{if(c.signal.aborted)return;if(e.status===401)onLogout();else{setData(null);setForm(null);setError(e.message);}});return()=>c.abort();},[workspace,version,onLogout]);
  const reload=()=>setVersion(v=>v+1);
  const choose=row=>{setForm(serviceForm(row));setError('');setNotice('');};
  function change(key,value){setForm(f=>({...f,[key]:value}));}
  function toggle(id,checked){setForm(f=>{const assignments={...f.assignments};if(checked)assignments[id]={custom_duration_minutes:'',custom_price:''};else delete assignments[id];return {...f,assignments};});}
  function override(id,key,value){setForm(f=>({...f,assignments:{...f.assignments,[id]:{...f.assignments[id],[key]:value}}}));}
  async function save(e){e.preventDefault();if(lock.current)return;let body;try{body = { ...servicePayload(form), currency: data.currency };}catch(err){setError(err.message);return;}lock.current=true;setBusy(true);setError('');setNotice('');
    try{await serviceRequest(workspace,form.id?`${form.id}/update`:'',{body});if(!mounted.current)return;setForm(null);setNotice('Usluga je spremljena.');reload();}
    catch(err){if(!mounted.current)return;if(err.status===401)onLogout();else{setError(err.message);if(err.status===403){setForm(null);setData(null);}if(err.status===409||err.status===0||!err.status){setForm(null);reload();}}}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  async function archiveService(row) {
    if (lock.current || form || row.assignments.length) return;
    if (!(await ask("Usluga će nestati iz ponude. Povijest rezervacija ostaje sačuvana. Radnju nije moguće poništiti iz ovog sučelja.", {
      title: `Izbrisati uslugu ${row.name}?`, confirmLabel: "Izbriši", danger: true
    })) || lock.current || !mounted.current) return;
    lock.current = true;
    setBusy(true); setError(""); setNotice("");
    try {
      await serviceRequest(workspace, `${row.id}/archive`, { body: { version: row.version } });
      if (mounted.current) { setNotice("Usluga je izbrisana."); reload(); }
    } catch (err) {
      if (!mounted.current) return;
      if (err.status === 401) onLogout();
      else { setError(err.message); if (err.status === 403) setData(null); else reload(); }
    } finally { lock.current = false; if (mounted.current) setBusy(false); }
  }
  const workers = data?.employees||[], byId=new Map(workers.map(w=>[w.id,w]));
  const shown=(data?.services||[]).filter(s=>(filter==='all'||(filter==='active')===s.active)&&`${s.name} ${s.description||''}`.toLocaleLowerCase('hr').includes(search.trim().toLocaleLowerCase('hr')));
  return <div className={styles.page}>
    <section className={styles.panel}><div className={styles.header}><div><h2>Usluge salona</h2><p className={styles.muted}>{data?`${data.services.filter(s=>s.active).length} aktivnih · ${data.services.length} ukupno`:'Učitavanje…'}</p></div><div className={styles.actions}><button type="button" disabled={busy||Boolean(form)} onClick={()=>{setError('');reload();}}>Osvježi</button><button type="button" className={styles.primary} disabled={!data||busy||Boolean(form)} onClick={()=>choose(null)}>+ Dodaj uslugu</button></div></div>
    <div className={styles.filters}><label>Pretraži<input type="search" value={search} onChange={e=>setSearch(e.target.value)}/></label><label>Status<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">Sve</option><option value="active">Aktivne</option><option value="inactive">Neaktivne</option></select></label></div></section>
    {error&&!form&&<div className={styles.error} role="alert">{error}{!data&&<button type="button" onClick={refresh}>Osvježi pristup</button>}</div>}{notice&&<p className={styles.notice} role="status">{notice}</p>}
    {form&&<FormSheet label="Obrazac usluge" busy={busy} onClose={()=>{setForm(null);setError('');}}><section className={styles.panel} aria-label="Obrazac usluge"><div className={styles.header}><h2>{form.id?'Uredi uslugu':'Nova usluga'}</h2><button type="button" disabled={busy} onClick={()=>{setForm(null);setError('');}}>Zatvori</button></div>{error&&<p role="alert" className={styles.error}>{error}</p>}<form onSubmit={save}><fieldset disabled={busy} className={styles.fields}>
      <label className={styles.wide}>Naziv usluge<input required maxLength={150} value={form.name} onChange={e=>change('name',e.target.value)}/></label>
      <label>Trajanje (min)<input type="number" min="1" max="1440" step="1" required value={form.duration_minutes} onChange={e=>change('duration_minutes',e.target.value)}/></label>
      <label>Cijena ({data.currency})<input inputMode="decimal" placeholder="Neobavezno" value={form.price} onChange={e=>change('price',e.target.value)}/></label>
      <label className={styles.wide}>Opis (neobavezno)<textarea maxLength={1000} rows={2} value={form.description} onChange={e=>change('description',e.target.value)}/></label>
      <label className={`${styles.check} ${styles.wide}`}><input type="checkbox" checked={form.active} onChange={e=>change('active',e.target.checked)}/> Aktivna usluga</label>
      <p className={`${styles.muted} ${styles.wide}`}>Neaktivna usluga neće se nuditi za nove rezervacije. Postojeći termini ostaju spremljeni.</p>
      <div className={styles.wide}><h3>Tko pruža ovu uslugu?</h3><p className={styles.muted}>Označite zaposlenike. Posebnu cijenu ili trajanje unesite samo ako se razlikuju od standardnih. Prazno polje koristi standardnu vrijednost.</p>
      <div className={styles.workers}>{workers.length===0&&<p className={styles.muted}>Prvo dodajte zaposlenike ili spremite uslugu bez dodjele.</p>}{workers.map(w=>{const a=form.assignments[w.id];return <div className={styles.worker} key={w.id}><label className={styles.check}><input type="checkbox" checked={Boolean(a)} disabled={!w.active&&!a} onChange={e=>toggle(w.id,e.target.checked)}/><span>{w.name}{!w.active?' (neaktivan)':''}</span></label>{a&&<div className={styles.overrides}><label>Posebno trajanje (min)<input type="number" min="1" max="1440" step="1" disabled={!w.active} placeholder={form.duration_minutes||'Standardno'} value={a.custom_duration_minutes} onChange={e=>override(w.id,'custom_duration_minutes',e.target.value)}/></label><label>Posebna cijena ({data.currency})<input inputMode="decimal" disabled={!w.active} placeholder={form.price||'Standardno'} value={a.custom_price} onChange={e=>override(w.id,'custom_price',e.target.value)}/></label></div>}</div>;})}</div>
      {!Object.keys(form.assignments).length&&<p className={styles.muted}>Bez dodijeljenih zaposlenika usluga nije dostupna za rezerviranje.</p>}</div>
      <div className={`${styles.actions} ${styles.wide}`}><button type="submit" className={styles.primary}>{busy?'Spremanje…':'Spremi uslugu'}</button><button type="button" onClick={()=>{setForm(null);setError('');}}>Odustani</button></div>
    </fieldset></form></section></FormSheet>}
    {data&&<div className={styles.cards}>{shown.length===0&&<p className={styles.muted}>Nema usluga za odabrani filter.</p>}{shown.map(s=><article key={s.id} className={styles.panel}><div className={styles.header}><div><h3>{s.name}</h3><p className={styles.muted}>{s.duration_minutes} min · {money(s.price,data.currency)}</p></div><span className={s.active?styles.active:styles.muted}>{s.active?'Aktivna':'Neaktivna'}</span></div>{s.description&&<p className={styles.description}>{s.description}</p>}<div className={styles.assignmentList}><strong>Zaposlenici ({s.assignments.filter(a=>byId.get(a.employee_id)?.active).length} aktivnih)</strong>{!s.assignments.length&&<p className={styles.muted}>Nije dodijeljena nijednom zaposleniku.</p>}{s.assignments.map(a=><div className={styles.assignment} key={a.employee_id}><span>{byId.get(a.employee_id)?.name||'Zaposlenik'}{!byId.get(a.employee_id)?.active?' (neaktivan)':''}</span><span className={styles.muted}>{a.custom_duration_minutes??s.duration_minutes} min · {money(a.custom_price??s.price,data.currency)}{a.custom_duration_minutes!=null||a.custom_price!=null?' · Posebno':''}</span></div>)}</div><div className={styles.actions}><button type="button" disabled={busy||Boolean(form)} onClick={()=>choose(s)}>Uredi uslugu</button>
          {s.assignments.length === 0 && (
            <button type="button" className={styles.danger} disabled={busy || Boolean(form)}
              onClick={() => archiveService(s)}>Izbriši uslugu</button>
          )}</div></article>)}</div>}
  </div>;
}
