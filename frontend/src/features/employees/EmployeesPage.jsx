import {useConfirm} from '../../layouts/useConfirm';
import {useEffect,useRef,useState} from 'react';
import {Link} from 'react-router-dom';
import {useWorkspace} from '../workspace/WorkspaceContext';
import {employeeRequest} from './employeeApi';
import FormSheet from '../../layouts/FormSheet';
import styles from './EmployeesPage.module.css';

const accountLabel={inactive:'Pristup aplikaciji nije aktivan',ready:'Pristup aplikaciji omogućen',setup:'Čeka postavljanje lozinke'};
export default function EmployeesPage(){
  const ask=useConfirm();
  const {workspace,onLogout,refresh}=useWorkspace();
  const [data,setData]=useState(null),[version,setVersion]=useState(0),[error,setError]=useState(''),[busy,setBusy]=useState(false),[form,setForm]=useState(null),[setup,setSetup]=useState(null),[notice,setNotice]=useState(''),[search,setSearch]=useState(''),[filter,setFilter]=useState('all');
  const [access,setAccess]=useState(false),[menu,setMenu]=useState(null);
  const lock=useRef(false), mounted=useRef(true);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;}},[]);
  useEffect(()=>{const c=new AbortController();employeeRequest(workspace,'',{signal:c.signal}).then(r=>{if(!c.signal.aborted)setData(r);}).catch(e=>{if(c.signal.aborted)return;if(e.status===401)onLogout();else{setData(null);setForm(null);setSetup(null);setError(e.message);}});return()=>c.abort();},[workspace,version,onLogout]);
  const reload=()=>setVersion(v=>v+1);
  async function action(path,body,auth=false,expectSetup=auth){
    if(lock.current)return;lock.current=true;setBusy(true);setError('');setNotice('');setSetup(null);setMenu(null);
    try{const result=await employeeRequest(workspace,path,{body,auth});if(!mounted.current)return;
      if(expectSetup){if(typeof result.setup_token!=='string')throw Error('Sustav nije vratio kod. Provjerite pristup zaposlenika prije ponavljanja.');setSetup(result);}
      setForm(null);setNotice(expectSetup?'Kod za postavljanje lozinke je spreman.':'Promjena je spremljena.');reload();}
    catch(e){if(!mounted.current)return;if(e.status===401)onLogout();else{setError(e.message);if(e.status===403){setData(null);setForm(null);setSetup(null);}if(e.status===409||e.status===0||!e.status){setForm(null);reload();}}}
    finally{lock.current=false;if(mounted.current)setBusy(false);}
  }
  function submit(e){e.preventDefault();const values=new FormData(e.currentTarget);
    if(form.kind==='account')return action('accounts',{role:'employee',tenant_id:workspace.tenant_id,salon_id:workspace.salon_id,employee_id:form.employee.id,email:String(values.get('email')).trim(),full_name:form.employee.name},true);
    const fields={name:String(values.get('name')).trim(),phone_number:String(values.get('phone')).trim()||null};
    if(form.kind==='edit')return action(`${form.employee.id}/update`,{...fields,active:form.employee.active?'yes':'no',version:form.employee.version});
    const withAccess=form.kind==='create'&&access;
    return action('',{...fields,...(withAccess?{email:String(values.get('email')).trim()}:{})},false,withAccess);
  }
  const choose=f=>{setSetup(null);setNotice('');setError('');setMenu(null);setAccess(false);setForm(f);};
  const shown=(data?.employees||[]).filter(e=>(filter==='all'||(filter==='active')===e.active)&&`${e.name} ${e.phone_number||''}`.toLocaleLowerCase('hr').includes(search.toLocaleLowerCase('hr').trim()));
  return <div className={styles.page}>
    <section className={styles.panel}><div className={styles.header}><div><h2>Zaposlenici salona</h2><p className={styles.muted}>{data?`${data.employees.filter(e=>e.active).length} aktivnih · ${data.employees.length} ukupno`:'Učitavanje…'}</p></div><div className={styles.actions}><button type="button" onClick={()=>{setError('');reload();}} disabled={busy}>Osvježi</button><button type="button" className={styles.primary} disabled={busy||!data} onClick={()=>choose({kind:'create'})}>+ Dodaj zaposlenika</button></div></div>
    <div className={styles.filters}><label>Pretraži<input type="search" value={search} onChange={e=>setSearch(e.target.value)}/></label><label>Status<select value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">Svi</option><option value="active">Aktivni</option><option value="inactive">Neaktivni</option></select></label></div></section>
    {error&&!form&&<div role="alert" className={styles.error}>{error}{!data&&<button type="button" onClick={refresh}>Osvježi pristup</button>}</div>}{notice&&!setup&&<p className={styles.notice} role="status">{notice}</p>}
    {setup&&<FormSheet label="Kod za postavljanje lozinke" busy={busy} onClose={()=>setSetup(null)}><section className={styles.panel} aria-label="Jednokratni kod"><h2>Jednokratni kod za lozinku</h2><p className={styles.muted}>Predajte kod zaposleniku sigurnim putem. Na stranici za prijavu odabire postavljanje ili resetiranje lozinke. Kod vrijedi do {new Date(setup.expires_at).toLocaleString('hr-HR')} i prikazuje se samo sada.</p><input aria-label="Jednokratni kod" readOnly value={setup.setup_token} onFocus={e=>e.target.select()}/><div className={styles.actions}><button type="button" onClick={async()=>{try{await navigator.clipboard.writeText(setup.setup_token);setNotice('Kod je kopiran.');}catch{setNotice('Označite i kopirajte kod ručno.');}}}>Kopiraj kod</button><button type="button" onClick={()=>setSetup(null)}>Sakrij kod</button></div>{notice&&<p className={styles.notice} role="status">{notice}</p>}</section></FormSheet>}
    {form&&<FormSheet label="Obrazac zaposlenika" busy={busy} onClose={()=>{setForm(null);setError('');}}><section className={styles.panel} aria-label="Obrazac zaposlenika"><div className={styles.header}><h2>{({create:'Novi zaposlenik',edit:'Uredi zaposlenika',account:'Omogući pristup aplikaciji'})[form.kind]}</h2><button type="button" disabled={busy} onClick={()=>{setForm(null);setError('');}}>Zatvori</button></div>{error&&<p role="alert" className={styles.error}>{error}</p>}<form key={`${form.kind}:${form.employee?.id||''}`} onSubmit={submit}><fieldset disabled={busy} className={styles.fields}>
    {form.kind==='account'?<><p className={styles.wide}>Zaposlenik: {form.employee.name}</p><label>E-mail zaposlenika<input name="email" type="email" autoComplete="off" maxLength={255} required/></label><p className={`${styles.muted} ${styles.wide}`}>Nakon spremanja dobit ćete kod za postavljanje njegove lozinke.</p></>:<><label>Ime i prezime<input name="name" required maxLength={150} defaultValue={form.employee?.name||''}/></label><label>Telefon (neobavezno)<input name="phone" type="tel" maxLength={30} defaultValue={form.employee?.phone_number||''}/></label>{form.kind==='create'&&<div className={`${styles.accessBox} ${styles.wide}`}><label className={styles.check}><input type="checkbox" checked={access} onChange={e=>setAccess(e.target.checked)}/> Omogući pristup aplikaciji</label><p className={styles.muted}>{access?'Zaposlenik može pregledavati vlastiti raspored i rezervacije. Nakon spremanja dobit ćete kod za njegovu lozinku.':'Zaposlenik može primati rezervacije i bez vlastite prijave. Ako dodajete sebe, ostavite ovu opciju isključenu i koristite svoj postojeći vlasnički račun.'}</p>{access&&<label>E-mail zaposlenika<input name="email" type="email" autoComplete="off" maxLength={255} required/></label>}</div>}</>}
    <button type="submit" className={styles.primary}>{busy?'Spremanje…':form.kind==='create'?'Dodaj zaposlenika':form.kind==='account'?'Omogući pristup':'Spremi'}</button></fieldset></form></section></FormSheet>}
    <section className={styles.cards} aria-label="Popis zaposlenika">{data&&shown.length===0&&<p className={styles.muted}>Nema zaposlenika za odabrane filtre.</p>}{shown.map(e=><article className={styles.panel} key={e.id}><div className={styles.header}><div className={styles.person}><span className={styles.avatar} aria-hidden="true">{e.name.trim().split(/\s+/).slice(0,2).map(n=>n[0]?.toUpperCase()).join('')}</span><div><h2>{e.name}</h2><p className={styles.muted}>{e.is_self?'Vlasnik · Vi':'Zaposlenik'}</p></div></div><span className={e.active?styles.active:styles.muted}>{e.active?'Aktivan':'Neaktivan'}</span></div>{e.phone_number&&<p className={styles.muted}>{e.phone_number}</p>}{!e.is_self&&<p className={styles.muted}>{e.account_conflict?'Pristup nije moguće provjeriti – obratite se podršci.':e.account?`${accountLabel[e.account.state]||'Pristup aplikaciji'}${e.account.email?` · ${e.account.email}`:''}`:'Bez pristupa aplikaciji'}</p>}<div className={styles.actions}><Link className={styles.link} to={`/calendar?employee=${encodeURIComponent(e.id)}`}>Raspored</Link><button type="button" disabled={busy} onClick={()=>choose({kind:'edit',employee:e})}>Uredi</button><button type="button" className={styles.more} aria-label={`Više opcija za ${e.name}`} aria-expanded={menu===e.id} disabled={busy} onClick={()=>setMenu(m=>m===e.id?null:e.id)}>⋯</button></div>{menu===e.id&&<div className={styles.moreActions}>{e.active&&!e.account&&!e.account_conflict&&!e.is_self&&<button type="button" disabled={busy} onClick={()=>choose({kind:'account',employee:e})}>Omogući pristup aplikaciji</button>}{!e.is_self&&e.account?.can_reset&&<button type="button" disabled={busy} onClick={async()=>{if(await ask('Resetiranjem se prekida postojeća prijava zaposlenika.',{title:'Resetirati lozinku?',confirmLabel:'Resetiraj',danger:true}))action(`accounts/${e.account.id}/reset-password`,{tenant_id:workspace.tenant_id},true);}}>Resetiraj lozinku</button>}<button type="button" className={e.active?styles.danger:''} disabled={busy} onClick={async()=>{if(await ask(e.active?(e.is_self?'Zadržavate vlasnički pristup. Buduće potvrđene rezervacije moraju se prvo riješiti.':'Buduće potvrđene rezervacije moraju se prvo riješiti.'):'Ponovno će biti aktiviran zaposlenik i njegov postojeći pristup.',{title:e.active?(e.is_self?'Deaktivirati moj raspored?':'Deaktivirati zaposlenika?'):'Aktivirati zaposlenika?',confirmLabel:e.active?'Deaktiviraj':'Aktiviraj',danger:e.active}))action(`${e.id}/update`,{name:e.name,phone_number:e.phone_number,active:e.active?'no':'yes',version:e.version});}}>{e.active?(e.is_self?'Deaktiviraj moj raspored':'Deaktiviraj zaposlenika'):(e.is_self?'Aktiviraj moj raspored':'Aktiviraj zaposlenika')}</button>
            {!e.is_self && (
              <button type="button" className={styles.danger} disabled={busy}
                onClick={async () => {
                  if (await ask(
                    "Zaposlenik više neće biti na popisu, primati rezervacije ni imati pristup ovom salonu. Povijest ostaje sačuvana. Buduće i tekuće potvrđene termine prvo riješite. Brisanje nije moguće poništiti iz ovog sučelja.",
                    { title: `Izbrisati zaposlenika ${e.name}?`, confirmLabel: "Izbriši", danger: true }
                  )) {
                    action(`${e.id}/archive`, { version: e.version });
                  }
                }}>
                Izbriši zaposlenika
              </button>
            )}
</div>}</article>)}</section>
  </div>;
}
