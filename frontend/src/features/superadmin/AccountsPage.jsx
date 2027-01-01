import {useEffect,useRef,useState} from 'react';
import {useWorkspace} from '../workspace/WorkspaceContext';
import styles from './AccountsPage.module.css';

const roleLabel = {owner:'Vlasnik',employee:'Zaposlenik'};
const blank = {email:'',full_name:'',tenant_id:''};
const directoryUrl='/api/superadmin/accounts';
async function request(path,{body,signal}={}){
  const response=await fetch(path,{method:body===undefined?'GET':'POST',credentials:'include',cache:'no-store',redirect:'error',signal,
    headers:body===undefined?{Accept:'application/json'}:{Accept:'application/json','Content-Type':'application/json'},
    ...(body===undefined?{}:{body:JSON.stringify(body)})});
  if(!response.ok)throw Object.assign(new Error(({400:'Provjerite unesene podatke.',401:'Sesija je istekla.',403:'Pristup nije dopušten.',404:'Račun nije dostupan.',409:'Račun već postoji ili su podaci promijenjeni. Osvježite popis.'})[response.status]||'Zahtjev nije uspio. Provjerite stanje prije ponavljanja.'),{status:response.status});
  return response.json();
}
function roleOf(a){return a.is_super_admin?'superadmin':a.memberships.some(m=>m.role==='owner')?'owner':a.memberships.some(m=>m.role==='employee')?'employee':'unassigned';}
function statusOf(a){return !a.is_active?'inactive':a.password_set?'active':'setup';}
function statusLabel(a){return !a.is_active?'Neaktivan':a.password_set?'Aktivan':a.setup_pending?'Čeka postavljanje lozinke':'Potreban novi kod';}

export default function AccountsPage(){
  const {onLogout}=useWorkspace();
  const [data,setData]=useState(null),[loading,setLoading]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState(''),[revision,setRevision]=useState(0);
  const [query,setQuery]=useState(''),[role,setRole]=useState('all'),[status,setStatus]=useState('all');
  const [editor,setEditor]=useState(null),[draft,setDraft]=useState(blank),[busy,setBusy]=useState(false),[formError,setFormError]=useState(''),[code,setCode]=useState(null),[copied,setCopied]=useState(false);
  const lock=useRef(false),dialog=useRef(null),focus=useRef(null),mounted=useRef(false);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  useEffect(()=>{const c=new AbortController();setLoading(true);setError('');
    request(directoryUrl,{signal:c.signal}).then(value=>{if(!c.signal.aborted){setData(value);setLoading(false);}}).catch(e=>{if(c.signal.aborted)return;setData(null);setLoading(false);if(e.status===401)onLogout();else setError(e.message);});return()=>c.abort();},[revision,onLogout]);
  useEffect(()=>{if(!editor)return;const node=dialog.current;focus.current=document.activeElement;if(typeof node.showModal==='function')node.showModal();else node.setAttribute('open','');return()=>{if(node.open&&typeof node.close==='function')node.close();else node.removeAttribute('open');if(focus.current?.isConnected)focus.current.focus();};},[Boolean(editor)]);
  function open(kind,account=null){setDraft({...blank});setCode(null);setCopied(false);setFormError('');setNotice('');setEditor({kind,account});}
  function close(){if(lock.current)return;setCode(null);setEditor(null);setFormError('');setCopied(false);}
  async function save(event){event.preventDefault();if(lock.current||!editor||code)return;lock.current=true;setBusy(true);setFormError('');
    try{
      let result;
      if(editor.kind==='create')result=await request('/api/auth/accounts',{body:{email:draft.email.trim(),full_name:draft.full_name.trim()||null,role:'owner',tenant_id:draft.tenant_id}});
      else if(editor.kind==='reset')result=await request(`/api/auth/accounts/${encodeURIComponent(editor.account.id)}/reset-password`,{body:{}});
      else result=await request(`${directoryUrl}/${encodeURIComponent(editor.account.id)}/status`,{body:{status:editor.account.is_active?'inactive':'active',version:editor.account.version}});
      if(!mounted.current)return;
      if(editor.kind==='status'){setNotice('Status računa je ažuriran.');setEditor(null);}
      else if(typeof result?.setup_token==='string'&&typeof result?.expires_at==='string'){setCode({token:result.setup_token,expires:result.expires_at});}
      else {setEditor(null);setError('Zahtjev je izvršen, ali kod nije dostupan. Osvježite popis i izdajte novi kod ako je potrebno.');}
      setRevision(v=>v+1);
    }catch(e){if(!mounted.current)return;if(e.status===401)onLogout();else setFormError(e.message);}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  async function copy(){try{await navigator.clipboard.writeText(code.token);setCopied(true);}catch{setFormError('Kopiranje nije uspjelo. Označite kod i kopirajte ga ručno.');}}
  const term=query.trim().toLocaleLowerCase('hr');
  const accounts=(data?.accounts||[]).filter(a=>(role==='all'||role==='unassigned'&&roleOf(a)==='unassigned'||role==='superadmin'&&a.is_super_admin||!a.is_super_admin&&a.memberships.some(m=>m.role===role))&&(status==='all'||statusOf(a)===status)&&[a.email,a.full_name,...a.memberships.flatMap(m=>[m.tenant_name,m.salon_name,m.employee_name])].filter(Boolean).join(' ').toLocaleLowerCase('hr').includes(term));
  return <div className={styles.page}>
    <section className={styles.panel}><div className={styles.heading}><div><h2>Pregled računa</h2><p>Vlasnici, zaposlenici i računi platforme. Novi zaposlenici i dalje se dodaju iz salona.</p></div><button className={styles.primary} disabled={loading||!data?.tenants.length} onClick={()=>open('create')}>+ Novi vlasnik</button></div>
    <div className={styles.filters}><label>Pretraži<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Ime, e-mail ili salon"/></label><label>Uloga<select value={role} onChange={e=>setRole(e.target.value)}><option value="all">Sve uloge</option><option value="owner">Vlasnik</option><option value="employee">Zaposlenik</option><option value="superadmin">Superadmin</option><option value="unassigned">Bez dodjele</option></select></label><label>Status<select value={status} onChange={e=>setStatus(e.target.value)}><option value="all">Svi statusi</option><option value="active">Aktivni</option><option value="inactive">Neaktivni</option><option value="setup">Postavljanje lozinke</option></select></label><button disabled={loading} onClick={()=>setRevision(v=>v+1)}>Osvježi</button></div>
    {notice&&<p role="status" className={styles.notice}>{notice}</p>}{error&&<p role="alert" className={styles.error}>{error}</p>}{loading?<p role="status">Učitavanje računa…</p>:data&&<><p>{accounts.length} računa</p><div className={styles.cards}>{accounts.map(a=><article className={styles.salon} key={a.id}><div className={styles.heading}><h3>{a.full_name||a.email||'Račun bez e-maila'}</h3><span className={a.is_active?styles.active:styles.inactive}>{statusLabel(a)}</span></div><p>{a.email||'—'}</p>{a.is_super_admin?<strong>Superadmin · zaštićeni račun</strong>:<div className={styles.channels}>{a.memberships.length?a.memberships.map((m,i)=><p key={i}><strong>{roleLabel[m.role]} · {m.tenant_name}</strong>{m.salon_name&&` / ${m.salon_name}`} · {m.effective?'Dodjela aktivna':'Dodjela neaktivna'}</p>):<p>Bez dodijeljenog pristupa.</p>}</div>}
    {!a.is_super_admin&&a.email&&<div className={styles.actions}>{a.is_active&&<button onClick={()=>open('reset',a)}>{a.password_set?'Resetiraj lozinku':'Izdaj novi kod'}</button>}<button className={a.is_active?styles.danger:styles.primary} onClick={()=>open('status',a)}>{a.is_active?'Deaktiviraj račun':'Aktiviraj račun'}</button></div>}</article>)}</div>{!accounts.length&&<p>Nema rezultata.</p>}</>}
    </section>
    {editor&&<dialog className={styles.dialog} ref={dialog} aria-labelledby="account-editor-title" onCancel={e=>{e.preventDefault();close();}}><form className={styles.form} onSubmit={save}>
      <h2 id="account-editor-title">{code?'Jednokratni kod':editor.kind==='create'?'Novi vlasnik':editor.kind==='reset'?'Izdavanje koda za lozinku':editor.account.is_active?'Deaktiviraj račun':'Aktiviraj račun'}</h2>
      {code?<><p>Kod pokažite samo osobi kojoj račun pripada. Neće se ponovno prikazati nakon zatvaranja.</p><label>Kod za postavljanje lozinke<input readOnly value={code.token} autoComplete="off" onFocus={e=>e.target.select()}/></label><p>Vrijedi do: {new Date(code.expires).toLocaleString('hr-HR')}</p><p>Korisnik otvara Reservix i odabire postavljanje lozinke. Kod nije lozinka.</p><div className={styles.actions}><button type="button" onClick={copy}>{copied?'Kopirano':'Kopiraj kod'}</button><button type="button" className={styles.primary} onClick={close}>Zatvori</button></div></>:<>
      {editor.kind==='create'?<fieldset disabled={busy}><label>Poslovni subjekt<select required value={draft.tenant_id} onChange={e=>setDraft(d=>({...d,tenant_id:e.target.value}))}><option value="">Odaberite poslovni subjekt</option>{data.tenants.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label><label>Ime i prezime (neobavezno)<input maxLength={150} value={draft.full_name} onChange={e=>setDraft(d=>({...d,full_name:e.target.value}))}/></label><label>E-mail<input type="email" required maxLength={255} value={draft.email} onChange={e=>setDraft(d=>({...d,email:e.target.value}))}/></label><p>Vlasnik dobiva pristup svim aktivnim salonima odabranog poslovnog subjekta.</p></fieldset>:<><p>{editor.account.email}</p><p>{editor.kind==='reset'?'Izdavanje novog koda ukida postojeću lozinku i odjavljuje sve uređaje. Kod vrijedi jedan sat.':editor.account.is_active?'Račun gubi pristup svim svojim poslovnim subjektima. Sve sesije i neiskorišteni kodovi se opozivaju. Salon, zaposlenici i rezervacije ostaju nepromijenjeni.':'Vraća se mogućnost prijave uz postojeće aktivne dodjele. Ako lozinka nije postavljena, izdajte novi kod.'}</p></>}
      <div className={styles.actions}><button type="button" disabled={busy} onClick={close}>Odustani</button><button type="submit" disabled={busy} className={editor.kind==='status'&&editor.account.is_active?styles.danger:styles.primary}>{busy?'Spremanje…':editor.kind==='create'?'Kreiraj vlasnika':editor.kind==='reset'?'Izdaj kod':'Potvrdi'}</button></div></>}
      {formError&&<p role="alert" className={styles.error}>{formError}</p>}
    </form></dialog>}
  </div>;
}
