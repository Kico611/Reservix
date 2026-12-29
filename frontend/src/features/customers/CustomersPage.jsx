import {useEffect,useRef,useState} from 'react';
import {useWorkspace} from '../workspace/WorkspaceContext';
import {customerRequest} from './customerApi';
import styles from './CustomersPage.module.css';

const statusNames={confirmed:'Potvrđena',completed:'Završena',cancelled:'Otkazana',no_show:'Nedolazak'};
const sourceNames={admin:'Ručno',whatsapp:'WhatsApp',import:'Uvezena'};
function dateTime(iso,zone){return iso?new Intl.DateTimeFormat('hr-HR',{dateStyle:'medium',timeStyle:'short',timeZone:zone}).format(new Date(iso)):'—';}
function amount(row){return row.price===null?'—':`${Number(row.price).toLocaleString('hr-HR',{minimumFractionDigits:2,maximumFractionDigits:2})} ${row.currency==='BAM'?'KM':row.currency}`;}
function Pagination({page,more,onChange,disabled}){return <nav className={styles.pagination} aria-label="Stranice rezultata"><button type="button" disabled={disabled||page<=1} onClick={()=>onChange(page-1)}>Prethodna</button><span>Stranica {page}</span><button type="button" disabled={disabled||!more||page>=10000} onClick={()=>onChange(page+1)}>Sljedeća</button></nav>;}
function Contact({customer}){return <><strong>{customer.name||'Klijent bez imena'}</strong><span className={styles.muted}>{customer.phone_number||'Broj telefona nije dostupan'}</span></>;}

export default function CustomersPage(){
  const {workspace,onLogout,refresh}=useWorkspace();
  const [draft,setDraft]=useState(''),[q,setQ]=useState(''),[page,setPage]=useState(1),[list,setList]=useState(null),[listError,setListError]=useState('');
  const [chosen,setChosen]=useState(null),[historyPage,setHistoryPage]=useState(1),[detail,setDetail]=useState(null),[detailError,setDetailError]=useState('');
  const [edit,setEdit]=useState(false),[name,setName]=useState(''),[saving,setSaving]=useState(false),[notice,setNotice]=useState(''),[revision,setRevision]=useState(0);
  const lock=useRef(false),mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  useEffect(()=>{
    const ctl=new AbortController();setList(null);setListError('');
    customerRequest(workspace,'',{query:{q,page},signal:ctl.signal}).then(r=>{if(!ctl.signal.aborted)setList(r);}).catch(e=>{if(ctl.signal.aborted)return;if(e.status===401)onLogout();else{setListError(e.message);if(e.status===403){setDetail(null);setChosen(null);}}});
    return()=>ctl.abort();
  },[workspace,q,page,revision,onLogout]);
  useEffect(()=>{
    setDetail(null);setDetailError('');if(!chosen)return;
    const ctl=new AbortController();customerRequest(workspace,chosen,{query:{page:historyPage},signal:ctl.signal}).then(r=>{if(!ctl.signal.aborted)setDetail(r);}).catch(e=>{if(ctl.signal.aborted)return;if(e.status===401)onLogout();else setDetailError(e.message);});
    return()=>ctl.abort();
  },[workspace,chosen,historyPage,revision,onLogout]);
  function choose(id){setChosen(id);setHistoryPage(1);setDetail(null);setEdit(false);setNotice('');}
  function search(e){e.preventDefault();setQ(draft.trim());setPage(1);setRevision(v=>v+1);}
  async function save(e){
    e.preventDefault();if(lock.current||!detail)return;lock.current=true;setSaving(true);setNotice('');
    try{await customerRequest(workspace,`${chosen}/rename`,{body:{name:name.trim(),version:detail.customer.version}});if(mounted.current){setEdit(false);setNotice('Ime klijenta je spremljeno.');setRevision(v=>v+1);}}
    catch(err){if(mounted.current){if(err.status===401)onLogout();else if(err.status===403){setChosen(null);setDetail(null);refresh();}else{setNotice(err.message);if(err.status===409){setEdit(false);setRevision(v=>v+1);}}}}
    finally{lock.current=false;if(mounted.current)setSaving(false);}
  }
  if(chosen){const c=detail?.customer;return <section className={styles.panel}>
    <button type="button" disabled={saving} onClick={()=>choose(null)}>← Svi klijenti</button>
    {notice&&<p role="status" className={styles.notice}>{notice}</p>}
    {detailError?<div role="alert"><p>{detailError}</p><button type="button" onClick={()=>setRevision(v=>v+1)}>Pokušaj ponovno</button></div>:!detail?<p role="status">Učitavanje klijenta…</p>:<>
      <header className={styles.header}><div className={styles.contact}><h2>{c.name||'Klijent bez imena'}</h2><span className={styles.muted}>{c.phone_number||'Broj telefona nije dostupan'}</span></div><button type="button" disabled={saving} onClick={()=>{setName(c.name||'');setEdit(true);}}>Uredi ime</button></header>
      {edit&&<form className={styles.edit} onSubmit={save}><label>Ime i prezime<input required maxLength={150} value={name} onChange={e=>setName(e.target.value)} disabled={saving}/></label><p className={styles.muted}>Ime se ažurira u svim salonima vašeg poslovnog subjekta. Broj telefona nije moguće mijenjati ovdje.</p><div className={styles.actions}><button type="button" disabled={saving} onClick={()=>setEdit(false)}>Odustani</button><button className={styles.primary} disabled={saving||!name.trim()}>{saving?'Spremanje…':'Spremi ime'}</button></div></form>}
      <div className={styles.stats}>{[['Rezervacije',c.total],['Završeni posjeti',c.completed],['Otkazane',c.cancelled],['Nedolasci',c.no_show],['Budući termini',c.upcoming]].map(([label,value])=><div className={styles.stat} key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>
      <div className={styles.visit}><div><span>Zadnji završeni posjet</span><strong>{dateTime(c.last_visit,detail.timezone)}</strong></div><div><span>Sljedeći termin</span><strong>{dateTime(c.next_visit,detail.timezone)}</strong></div></div>
      <h3>Povijest rezervacija</h3>
      {!detail.appointments.length?<p className={styles.muted}>Nema rezervacija na ovoj stranici.</p>:<div className={styles.list}>{detail.appointments.map(a=><article key={a.id} className={styles.row}><div className={styles.contact}><strong>{a.service_name}</strong><span>{dateTime(a.starts_at,detail.timezone)} · {a.employee_name}</span><span className={styles.muted}>{sourceNames[a.source]||a.source} · {amount(a)}</span></div><span className={`${styles.status} ${styles[a.status]||''}`}>{statusNames[a.status]||a.status}</span></article>)}</div>}
      <Pagination page={historyPage} more={detail.has_more} disabled={saving||edit} onChange={setHistoryPage}/>
    </>}
  </section>;}
  return <section className={styles.panel}>
    <header className={styles.header}><div><h2>Popis klijenata</h2><p className={styles.muted}>Klijenti koji su rezervirali termin u ovom salonu.</p></div></header>
    <form className={styles.search} onSubmit={search}><label className={styles.searchLabel}>Pretraži klijente<input value={draft} onChange={e=>setDraft(e.target.value)} maxLength={150} placeholder="Ime ili broj telefona"/></label><button type="submit" className={styles.primary}>Pretraži</button>{q&&<button type="button" onClick={()=>{setDraft('');setQ('');setPage(1);}}>Očisti</button>}</form>
    {listError?<div role="alert"><p>{listError}</p><button type="button" onClick={()=>setRevision(v=>v+1)}>Pokušaj ponovno</button></div>:!list?<p role="status">Učitavanje klijenata…</p>:<>
      {!list.customers.length?<p className={styles.muted}>{q?'Nema klijenata za ovaj upit.':'Još nema klijenata s rezervacijama.'}</p>:<div className={styles.list}>{list.customers.map(c=><button className={styles.client} type="button" key={c.id} onClick={()=>choose(c.id)}><span className={styles.avatar} aria-hidden="true">{(c.name||'?').trim().slice(0,1).toUpperCase()}</span><span className={styles.contact}><Contact customer={c}/><span className={styles.muted}>{c.completed} završenih posjeta · {c.upcoming} budućih termina</span></span><span className={styles.arrow} aria-hidden="true">›</span></button>)}</div>}
      <Pagination page={page} more={list.has_more} onChange={setPage}/>
    </>}
  </section>;
}
