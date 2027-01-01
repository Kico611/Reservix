import {useEffect, useRef, useState} from 'react';
import {useWorkspace} from '../workspace/WorkspaceContext';
import styles from './SalonsPage.module.css';

const blank = {tenant_id:'', tenant_name:'', name:'', city:'', address:'', country:'BA'};
const statusLabel = {active:'Aktivan', inactive:'Neaktivan', suspended:'Suspendiran'};

const lifecycleMessages={scope_busy:'U tijeku je obrada zahtjeva za ovaj subjekt ili kanal. Pokušajte ponovno.',upcoming_appointments:'Postoje potvrđene nadolazeće ili tekuće rezervacije. Najprije ih riješite u kalendaru.',channel_outbox_busy:'Na povezanom WhatsApp kanalu postoje poruke koje čekaju ili se šalju. Pričekajte da se obrada završi pa pokušajte ponovno.',tenant_inactive:'Najprije aktivirajte poslovni subjekt.'};
async function request(path='', {body,signal,tenant=false}={}) {
  const response = await fetch(`/api/superadmin/${tenant?'tenants':'salons'}${path}`, {credentials:'include', cache:'no-store', redirect:'error', signal,
    method:body?'POST':'GET', headers:body?{'Content-Type':'application/json',Accept:'application/json'}:{Accept:'application/json'},
    ...(body?{body:JSON.stringify(body)}:{})});
  if (!response.ok) {
    const message = {400:'Provjerite unesene podatke.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',404:'Salon ili poslovni subjekt više nije dostupan.',409:'Podaci su promijenjeni ili poslovni subjekt nije aktivan. Osvježite popis.'}[response.status];
    let detail;
    if(response.status===409){try{detail=(await response.json()).detail;}catch{/* keep safe generic message */}}
    throw Object.assign(new Error(lifecycleMessages[detail] || message || 'Zahtjev nije uspio. Provjerite stanje prije ponavljanja.'),{status:response.status});
  }
  return response.json();
}

export default function SalonsPage(){
  const {onLogout, refresh} = useWorkspace();
  const [data,setData] = useState(null), [error,setError] = useState(''), [status,setStatus] = useState(0), [notice,setNotice] = useState('');
  const [revision,setRevision] = useState(0), [query,setQuery] = useState(''), [filter,setFilter] = useState('all');
  const [editor,setEditor] = useState(null), [draft,setDraft] = useState(blank), [busy,setBusy] = useState(false), [formError,setFormError] = useState('');
  const [loading,setLoading] = useState(true);
  const lock = useRef(false);
  const dialog = useRef(null);
  const returnFocus = useRef(null);
  useEffect(()=>{
    const c = new AbortController();
    setLoading(true);setError('');setStatus(0);
    request('',{signal:c.signal}).then(value=>{if(!c.signal.aborted){setData(value);setLoading(false);}}).catch(e=>{
      if(c.signal.aborted)return;
      setLoading(false);setData(null);setStatus(e.status||0);
      if(e.status===401)onLogout();else setError(e.message);
    });
    return ()=>c.abort();
  },[revision,onLogout]);
  useEffect(()=>{
    if(!editor)return;
    const node=dialog.current;
    returnFocus.current=document.activeElement;
    if(typeof node.showModal==='function')node.showModal();else node.setAttribute('open','');
    return ()=>{if(node.open&&typeof node.close==='function')node.close();else node.removeAttribute('open');if(returnFocus.current?.isConnected)returnFocus.current.focus();};
  },[Boolean(editor)]);
  function open(salon){
    setFormError('');setNotice('');
    setDraft(salon?{name:salon.name,city:salon.city,address:salon.address||'',country:salon.country}: {...blank});
    setEditor(salon?{salon}:{salon:null});
  }
  function openStatus(target,tenant=false){
    setFormError('');setNotice('');
    setEditor({kind:'status',target,tenant,desired:tenant?(target.status==='active'?'inactive':'active'):(target.is_active?'inactive':'active')});
  }
  async function saveStatus(event){
    event.preventDefault();if(lock.current||editor?.kind!=='status')return;
    lock.current=true;setBusy(true);setFormError('');
    try{
      await request(`/${encodeURIComponent(editor.target.id)}/status`,{tenant:editor.tenant,body:{status:editor.desired,version:editor.target.version}});
      setNotice('Status je ažuriran.');setEditor(null);setRevision(v=>v+1);
    }catch(e){if(e.status===401)onLogout();else setFormError(e.message);}
    finally{lock.current=false;setBusy(false);}
  }
  function set(key,value){setDraft(old=>({...old,[key]:value}));setFormError('');}
  async function save(event){
    event.preventDefault();if(lock.current||!editor)return;
    lock.current=true;setBusy(true);setFormError('');
    const salon=editor.salon;
    const fields={name:draft.name,city:draft.city,address:draft.address};
    const body=salon?{...fields,version:salon.version}:{...fields,country:draft.country,...(draft.tenant_id?{tenant_id:draft.tenant_id}:{tenant_name:draft.tenant_name})};
    try{
      await request(salon?`/${encodeURIComponent(salon.id)}`:'',{body});
      setEditor(null);setNotice(salon?'Salon je ažuriran.':'Salon je kreiran. Sljedeći korak je dodjela vlasnika i WhatsApp kanala.');setRevision(v=>v+1);
    }catch(e){if(e.status===401)onLogout();else setFormError(e.message);}
    finally{lock.current=false;setBusy(false);}
  }
  const rows=(data?.salons||[]).filter(s=>{
    const active=s.is_active&&s.tenant_status==='active';
    return (filter==='all'||(filter==='active'?active:!active))&&`${s.name} ${s.tenant_name} ${s.city}`.toLocaleLowerCase('hr').includes(query.trim().toLocaleLowerCase('hr'));
  });
  return <div className={styles.page}>
    <section className={styles.panel}>
      <div className={styles.heading}><div><h2>Popis salona</h2><p>Poslovni subjekti, saloni i postojeće veze s kanalima.</p></div><button className={styles.primary} disabled={!data||loading||busy} onClick={()=>open(null)}>+ Novi salon</button></div>
      <div className={styles.filters}><label>Pretraži salone<input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Naziv, subjekt ili grad"/></label><label>Status<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">Svi</option><option value="active">Aktivni</option><option value="inactive">Neaktivni</option></select></label><button disabled={loading||busy} onClick={()=>setRevision(v=>v+1)}>Osvježi</button></div>
      {notice&&<p className={styles.notice} role="status">{notice}</p>}
      {error&&<div className={styles.error} role="alert">{error} <button onClick={()=>status===403?refresh():setRevision(v=>v+1)}>Pokušaj ponovno</button></div>}
      {loading?<p role="status">Učitavanje salona…</p>:data&&<><p>{rows.length} od {data.salons.length} salona</p><div className={styles.cards}>{rows.map(s=><article className={styles.salon} key={s.id}>
        <div className={styles.heading}><h3>{s.name}</h3><span className={s.is_active&&s.tenant_status==='active'?styles.active:styles.inactive}>{s.is_active&&s.tenant_status==='active'?'Aktivan':'Neaktivan'}</span></div>
        <p>{s.tenant_name} · {s.city} · {s.country}</p><p>{s.address||'Adresa nije unesena'}</p><p>{s.currency} · {s.timezone}</p><p>Poslovni subjekt: {statusLabel[s.tenant_status]||s.tenant_status}</p>
        <div className={styles.channels}>{s.channels.length?s.channels.map(c=><p key={c.id}>{c.name} · {c.type==='shared'?'Basic':'Pro'} · {statusLabel[c.status]||c.status}</p>):<p>Nema povezanog WhatsApp kanala.</p>}</div>
        <p>Vlastiti status salona: {s.is_active?'Aktivan':'Neaktivan'}</p>
        <div className={styles.actions}><button disabled={busy} onClick={()=>open(s)}>Uredi salon</button><button className={s.is_active?styles.danger:styles.primary} disabled={busy||(!s.is_active&&s.tenant_status!=='active')} onClick={()=>openStatus(s)}>{s.is_active?'Deaktiviraj salon':'Aktiviraj salon'}</button></div>
      </article>)}</div>{!rows.length&&<p>Nema salona za odabrane filtre.</p>}</>}
    </section>
    {data&&!loading&&<section className={styles.panel}><details><summary>Poslovni subjekti ({data.tenants.length})</summary><div className={styles.tenantList}>{data.tenants.map(t=><article key={t.id} className={styles.salon}><div className={styles.heading}><h3>{t.name}</h3><span className={t.status==='active'?styles.active:styles.inactive}>{statusLabel[t.status]||t.status}</span></div><p>{data.salons.filter(s=>s.tenant_id===t.id).length} salona</p><button disabled={busy} onClick={()=>openStatus(t,true)}>Promijeni status subjekta</button></article>)}</div></details></section>}
    {editor&&<dialog ref={dialog} className={styles.dialog} aria-labelledby="platform-salon-title" onCancel={e=>{e.preventDefault();if(!busy)setEditor(null);}}>
      {editor.kind==='status'?<form onSubmit={saveStatus} className={styles.form}>
        <div className={styles.heading}><h2 id="platform-salon-title">Promijeni status</h2><button type="button" disabled={busy} onClick={()=>setEditor(null)} aria-label="Zatvori">×</button></div>
        <p>{editor.target.name}</p>
        {editor.tenant?<label>Novi status<select value={editor.desired} disabled={busy} onChange={e=>{setEditor({...editor,desired:e.target.value});setFormError('');}}><option value="active">Aktivan</option><option value="inactive">Neaktivan</option><option value="suspended">Suspendiran</option></select></label>:<p>Novi status: {statusLabel[editor.desired]}</p>}
        <p>{editor.desired==='active'?'Ponovno se omogućuje pristup prema postojećoj konfiguraciji.':'Zaustavlja se pristup i rezerviranje za odabrani opseg. Postojeće rezervacije ne otkazuju se automatski.'}</p>
        {editor.tenant&&<p>Promjena se primjenjuje na poslovni subjekt i sve njegove salone. Vlastiti status svakog salona ostaje sačuvan.</p>}
        <p>Ostali saloni na istom WhatsApp kanalu ne mijenjaju status.</p>
        {formError&&<p className={styles.error} role="alert">{formError}</p>}
        <div className={styles.actions}><button type="button" disabled={busy} onClick={()=>setEditor(null)}>Odustani</button><button type="submit" disabled={busy} className={editor.desired==='active'?styles.primary:styles.danger}>{busy?'Spremanje…':'Potvrdi promjenu statusa'}</button></div>
      </form>:<form onSubmit={save} className={styles.form}><div className={styles.heading}><h2 id="platform-salon-title">{editor.salon?'Uredi salon':'Novi salon'}</h2><button type="button" disabled={busy} onClick={()=>setEditor(null)} aria-label="Zatvori">×</button></div>
      <fieldset disabled={busy}>
        {!editor.salon&&<><label>Poslovni subjekt<select value={draft.tenant_id} onChange={e=>set('tenant_id',e.target.value)}><option value="">Kreiraj novi poslovni subjekt</option>{data?.tenants.filter(t=>t.status==='active').map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label>{!draft.tenant_id&&<label>Naziv poslovnog subjekta<input required maxLength={150} value={draft.tenant_name} onChange={e=>set('tenant_name',e.target.value)}/></label>}</>}
        <label>Naziv salona<input required maxLength={150} value={draft.name} onChange={e=>set('name',e.target.value)}/></label><label>Grad<input required maxLength={100} value={draft.city} onChange={e=>set('city',e.target.value)}/></label><label>Adresa (neobavezno)<input maxLength={255} value={draft.address} onChange={e=>set('address',e.target.value)}/></label>
        {!editor.salon?<><label>Država<select value={draft.country} onChange={e=>set('country',e.target.value)}><option value="BA">Bosna i Hercegovina</option><option value="HR">Hrvatska</option></select></label><p>Valuta i vremenska zona: {draft.country==='BA'?'BAM · Europe/Sarajevo':'EUR · Europe/Zagreb'}</p><p>Novi salon bit će aktivan, ali bez WhatsApp kanala i vlasničkog računa.</p></>:<p>Država, valuta, vremenska zona i status ovdje se ne mijenjaju.</p>}
        {formError&&<p className={styles.error} role="alert">{formError}</p>}
        <div className={styles.actions}><button type="button" onClick={()=>setEditor(null)}>Odustani</button><button className={styles.primary} type="submit">{busy?'Spremanje…':'Spremi salon'}</button></div>
      </fieldset></form>}
    </dialog>}
  </div>;
}
